"""Antrean pengecekan toko.

Tiap barang dicari berurutan: Shopee, lalu Tokopedia, lalu toko lain. Toko
berikutnya hanya dibuka kalau barangnya belum ketemu.

Server tidak membuka situs toko sendiri. Tugasnya dikerjakan oleh salah satu dari
dua pembaca:
- `apify`  : scraper siap pakai di Apify, kalau pengguna mengisi key (lihat runner.py)
- `chrome` : ekstensi di Chrome pengguna, satu halaman demi satu halaman. Kalau toko
  meminta login atau verifikasi, antrean toko itu berhenti sampai pengguna
  menyelesaikannya, sementara barangnya tetap dicari di toko berikutnya.
"""

from __future__ import annotations

import json
import re
from typing import Any
from urllib.parse import quote

from .. import config, db
from ..registry import registry
from . import apify, shops, store

STALE_RUN_S = 90
SEEN_WINDOW_S = 75
BLOCK_TEXT = {
    "login": "Toko meminta login. Login sekali di Chrome Anda, lalu lanjutkan.",
    "verification": "Toko meminta verifikasi. Selesaikan di tab yang terbuka, lalu lanjutkan.",
    "denied": "Toko menolak halaman ini. Tunggu beberapa saat sebelum mencoba lagi.",
}


def shop_keyword(component: dict) -> str:
    """Kata kunci pendek untuk mencari di dalam satu toko; makin pendek makin besar peluang ketemu."""
    names = [group[0] for group in component["match"]["name"]][:2]
    attrs = component["match"].get("attrs", {})
    extra = {"awg": "awg {}", "volt": "{}v", "screw": "m{}", "pg": "pg{}"}
    tail = [extra[k].format(str(v["v"]).rstrip("0").rstrip(".") if isinstance(v["v"], float) else v["v"]) for k, v in attrs.items() if k in extra and v.get("crit")]
    if component["class"] in ("wire", "fastener"):
        names = names[:1]
    return " ".join(names + tail[:1])


def search_url(marketplace: str, keyword: str, kind: str = "search") -> str:
    if kind == "shop":
        slug, _, word = keyword.partition("|")
        if marketplace == "tokopedia":
            return f"https://www.tokopedia.com/{quote(slug)}/product?q={quote(word)}"
        return f"https://shopee.co.id/search?keyword={quote(word)}&shop={quote(slug)}"
    q = quote(keyword)
    return f"https://www.tokopedia.com/search?st=product&q={q}" if marketplace == "tokopedia" else f"https://shopee.co.id/search?keyword={q}"


def _recent(kind: str, marketplace: str, query: str) -> bool:
    hours = config.settings()["market"]["cache_hours"]
    r = db.row("SELECT finished FROM jobs WHERE kind=? AND marketplace=? AND query=? AND status='done' ORDER BY finished DESC LIMIT 1", (kind, marketplace, query))
    return bool(r and r["finished"] and db.now() - r["finished"] < hours * 3600)


def connected() -> bool:
    """Ekstensi Chrome sedang menyala."""
    b = db.get_meta("bridge") or {}
    return bool(b.get("seen") and db.now() - b["seen"] < SEEN_WINDOW_S)


def engine(marketplace: str, kind: str = "search") -> str | None:
    """Pembaca untuk satu tugas: Apify kalau key-nya ada, selain itu Chrome. None kalau tidak ada yang bisa."""
    chrome = marketplace in shops.CHROME
    if kind != "shop" and shops.SHOPS[marketplace]["detail" if kind == "product" else "search"] and apify.keys() and (apify.ready() or not (chrome and connected())):
        return "apify"
    return "chrome" if chrome else None


def enqueue(kind: str, marketplace: str, query: str, component_id: str | None = None, *, priority: int = 0, force: bool = False, by: str | None = None, chain: dict | None = None, status: str = "queued") -> str:
    """Hasil: queued | cached | duplicate."""
    if marketplace not in store.MARKETS:
        raise ValueError("Toko tidak dikenal")
    if not force and _recent(kind, marketplace, query):
        return "cached"
    by = by or engine(marketplace, kind)
    if by is None:
        raise ValueError(f"{store.MARKETS[marketplace]} hanya bisa dibaca lewat Apify. Isi key-nya di halaman Pengaturan.")
    if db.row("SELECT 1 AS x FROM jobs WHERE kind=? AND marketplace=? AND query=? AND status IN ('queued','running')", (kind, marketplace, query)):
        return "duplicate"
    with db.write() as c:
        c.execute("INSERT INTO jobs(kind, marketplace, query, component_id, status, priority, created, engine, chain) VALUES(?,?,?,?,?,?,?,?,?)",
                  (kind, marketplace, query, component_id, status, priority, db.now(), by, json.dumps(chain) if chain else None))
    return "queued"


def _wake() -> None:
    from . import runner
    runner.wake()


def enqueue_components(component_ids: list[str], marketplaces: list[str], *, force: bool = False, priority: int = 5, by: str | None = None) -> dict[str, int]:
    count = {"queued": 0, "cached": 0, "duplicate": 0}
    for cid in dict.fromkeys(component_ids):
        for market in marketplaces:
            count[enqueue("search", market, registry.get(cid)["keywords"][0], cid, priority=priority, force=force, by=by)] += 1
    _wake()
    return count


# ---------------------------------------------------------------- pencarian berurutan

def lineup() -> list[str]:
    """Toko yang bisa dibaca sekarang, sesuai urutannya. Tanpa Apify hanya toko yang bisa dibaca Chrome."""
    return [m for m in shops.order() if m in shops.CHROME or apify.keys()]


def settled(component_id: str, marketplace: str) -> bool:
    """Toko ini punya barang yang pasti cocok, harganya wajar, dan tidak habis."""
    return any(r["marketplace"] == marketplace and store.usable(r) for r in store.candidates(component_id))


def seek(component_ids: list[str], *, force: bool = False, priority: int = 5) -> dict[str, int]:
    """Cari tiap barang di toko pertama; toko berikutnya menyusul hanya kalau barangnya belum ketemu."""
    count = {"queued": 0, "cached": 0, "duplicate": 0}
    for cid in dict.fromkeys(component_ids):
        count[_step(cid, lineup(), force=force, priority=priority)] += 1
    _wake()
    return count


def _step(cid: str, rest: list[str], *, force: bool, priority: int) -> str:
    query = registry.get(cid)["keywords"][0]
    for i, market in enumerate(rest):
        if not force and _recent("search", market, query):
            if settled(cid, market):
                return "cached"
            continue
        if engine(market) == "chrome" and market in paused():     # menunggu pengguna login; barangnya sementara dicari di toko berikutnya
            enqueue("search", market, query, cid, priority=priority, force=True, status="blocked")
            continue
        return enqueue("search", market, query, cid, priority=priority, force=True, chain={"rest": rest[i + 1:], "force": force})
    return "cached"


def _advance(job: dict[str, Any]) -> None:
    plan = json.loads(job["chain"]) if job["chain"] else {}
    if plan.get("rest") and registry.has(job["component_id"]) and not settled(job["component_id"], job["marketplace"]):
        _step(job["component_id"], plan["rest"], force=plan["force"], priority=job["priority"])
        _wake()


def enqueue_shop_search(lines: list[dict[str, Any]], shops: int = 2) -> dict[str, Any]:
    """Cari sisa daftar belanja di toko yang sudah menjual sebagian barangnya, supaya ongkir berkurang."""
    needed = [ln["component_id"] for ln in lines]
    score: dict[tuple[str, str], dict[str, Any]] = {}
    for cid in needed:
        for r in store.candidates(cid):
            slug = shops.seller(r)
            if not slug or r["match_status"] != "accept" or any(f["kind"] in ("bait", "used", "high") for f in r["flags"]):
                continue
            s = score.setdefault((r["marketplace"], slug), {"shop": r["shop"], "has": set(), "sold": 0})
            s["has"].add(cid)
            s["sold"] = max(s["sold"], r["sold"] or 0)
    ranked = sorted(score.items(), key=lambda kv: (-len(kv[1]["has"]), -kv[1]["sold"]))[:shops]
    count = {"queued": 0, "cached": 0, "duplicate": 0}
    for (market, slug), s in ranked:
        for cid in needed:
            if cid not in s["has"]:
                count[enqueue("shop", market, f"{slug}|{shop_keyword(registry.get(cid))}", cid, priority=4)] += 1
    return {**count, "shops": [s["shop"] or slug for (_, slug), s in ranked]}


def enqueue_stock_check(listing_ids: list[int], *, force: bool = True) -> dict[str, int]:
    count = {"queued": 0, "cached": 0, "duplicate": 0}
    for lid in dict.fromkeys(listing_ids):
        r = db.row("SELECT url, marketplace FROM listings WHERE id=?", (lid,))
        if r and engine(r["marketplace"], "product"):
            count[enqueue("product", r["marketplace"], r["url"], priority=8, force=force)] += 1
    _wake()
    return count


# ---------------------------------------------------------------- jembatan ekstensi

def heartbeat(version: str = "") -> None:
    db.set_meta("bridge", {"seen": db.now(), "version": version})


def bridge_status() -> dict[str, Any]:
    b = db.get_meta("bridge") or {}
    counts = {r["status"]: r["n"] for r in db.rows("SELECT status, COUNT(*) AS n FROM jobs GROUP BY status")}
    since = db.now() - 6 * 3600
    recent = db.rows("SELECT * FROM jobs WHERE created > ? ORDER BY COALESCE(finished, started, created) DESC LIMIT 60", (since,))
    return {
        "connected": connected(), "seen": b.get("seen"), "version": b.get("version"),
        "old": bool(connected() and b.get("version")) and b["version"] != config.read_json(config.ROOT / "extension" / "manifest.json", {}).get("version"),
        "queued": counts.get("queued", 0), "running": counts.get("running", 0), "blocked": paused(), "recent": recent,
    }


def paused() -> dict[str, dict]:
    return db.get_meta("paused") or {}


def _pause(key: str, reason: str, text: str) -> None:
    p = paused()
    p[key] = {"reason": reason, "text": text, "at": db.now()}
    db.set_meta("paused", p)


def resume(marketplace: str) -> None:
    """Lanjutkan antrean yang tertahan: satu toko di Chrome, atau `apify` setelah key-nya diisi lagi."""
    p = paused()
    p.pop(marketplace, None)
    db.set_meta("paused", p)
    where, args = ("engine='apify'", ()) if marketplace == "apify" else ("engine='chrome' AND marketplace=?", (marketplace,))
    with db.write() as c:
        c.execute(f"UPDATE jobs SET status='queued', error=NULL, started=NULL WHERE status='blocked' AND {where}", args)
    _wake()


def _park(marketplace: str, reason: str) -> None:
    """Semua tugas toko ini menunggu pengguna; barangnya tetap dicari di toko berikutnya."""
    with db.write() as c:
        waiting = [dict(r) for r in c.execute("SELECT * FROM jobs WHERE marketplace=? AND engine='chrome' AND status IN ('queued','running')", (marketplace,))]
        c.executemany("UPDATE jobs SET status='blocked', error=?, chain=NULL WHERE id=?", [(reason, j["id"]) for j in waiting])
    for j in waiting:
        _advance(j)


def hold(batch: list[dict[str, Any]], text: str) -> None:
    """Tidak ada key Apify yang hidup: teruskan ke Chrome kalau tersambung, selain itu tunggu pengguna."""
    ids = {j["id"] for j in batch}
    chrome = connected()
    stuck = False
    with db.write() as c:
        for r in c.execute("SELECT id, marketplace, status FROM jobs WHERE engine='apify' AND status IN ('queued','running')").fetchall():
            if r["status"] == "running" and r["id"] not in ids:
                continue                                      # dikerjakan pekerja lain, yang akan mengurusnya sendiri
            if chrome and r["marketplace"] in shops.CHROME:
                c.execute("UPDATE jobs SET status='queued', engine='chrome', started=NULL WHERE id=?", (r["id"],))
            else:
                stuck = True
                c.execute("UPDATE jobs SET status='blocked', started=NULL, error=? WHERE id=?", (text, r["id"]))
    if stuck:
        _pause("apify", "keys", text)


def cancel_all() -> int:
    """Kosongkan antrean. Scraper Apify yang sedang berjalan ikut dihentikan oleh pekerjanya."""
    with db.write() as c:
        c.execute("UPDATE jobs SET status='failed', finished=?, error='Dihentikan' WHERE status='running' AND engine='apify'", (db.now(),))
        return c.execute("DELETE FROM jobs WHERE status IN ('queued','blocked')").rowcount


def next_job(version: str = "") -> dict[str, Any]:
    heartbeat(version)
    with db.write() as c:
        # Tugas yang menggantung (Chrome ditutup di tengah jalan) dikembalikan ke antrean.
        c.execute("UPDATE jobs SET status='queued', started=NULL WHERE status='running' AND engine='chrome' AND started < ?", (db.now() - STALE_RUN_S,))
        skip = list(paused())
        marks = f"AND marketplace NOT IN ({','.join('?' * len(skip))})" if skip else ""
        r = c.execute(f"SELECT * FROM jobs WHERE status='queued' AND engine='chrome' {marks} ORDER BY priority DESC, created LIMIT 1", tuple(skip)).fetchone()
        if r is not None:
            c.execute("UPDATE jobs SET status='running', started=? WHERE id=?", (db.now(), r["id"]))
    cfg = config.settings()["market"]
    if r is None:
        if cfg["auto_refresh"]:
            _refresh_stale(cfg["cache_hours"])
        return {"job": None, "delay_s": cfg["delay_s"]}
    job = dict(r)
    url = job["query"] if job["kind"] == "product" else search_url(job["marketplace"], job["query"], job["kind"])
    return {"job": {"id": job["id"], "kind": job["kind"], "marketplace": job["marketplace"], "url": url, "max": cfg["max_results"]}, "delay_s": cfg["delay_s"]}


def _refresh_stale(hours: float) -> None:
    """Pembaruan terjadwal: komponen pada proyek aktif yang datanya sudah melewati umur cache."""
    last = db.get_meta("auto_refresh_at", 0)
    if db.now() - last < 600:
        return
    db.set_meta("auto_refresh_at", db.now())
    known = {r["marketplace"] for r in db.rows("SELECT DISTINCT marketplace FROM jobs WHERE status='done'")} & set(shops.CHROME)
    if not known:
        return   # pengguna belum pernah menjalankan pengecekan sendiri
    wanted: list[str] = []
    for p in db.rows("SELECT data FROM projects WHERE updated > ? ORDER BY updated DESC LIMIT 5", (db.now() - 14 * 86400,)):
        wanted += [ln["component_id"] for ln in (json.loads(p["data"]).get("bom") or {}).get("rows", [])]
    # Selalu lewat Chrome: kredit Apify hanya terpakai kalau pengguna yang meminta.
    enqueue_components([c for c in wanted if registry.has(c) and registry.get(c)["keywords"]], sorted(known), priority=0, by="chrome")


def finish(job_id: int, payload: dict[str, Any]) -> dict[str, Any]:
    job = db.row("SELECT * FROM jobs WHERE id=?", (job_id,))
    if job is None:
        raise KeyError("Tugas tidak ditemukan")
    blocked = payload.get("blocked")
    if blocked:
        _pause(job["marketplace"], blocked, BLOCK_TEXT.get(blocked, BLOCK_TEXT["denied"]))
        _park(job["marketplace"], blocked)
        return {"status": "blocked"}
    if payload.get("error"):
        with db.write() as c:
            c.execute("UPDATE jobs SET status='failed', finished=?, error=? WHERE id=?", (db.now(), str(payload["error"])[:300], job_id))
        _advance(job)
        return {"status": "failed"}

    if job["kind"] == "product":
        product = payload.get("product")
        if product:
            store.save([{**product, "url": job["query"]}], detail=True)
        elif payload.get("gone"):
            with db.write() as c:
                c.execute("UPDATE listings SET gone=1, stock=0, last_checked=?, detail_checked=? WHERE url=?", (db.now(), db.now(), job["query"]))
        found = 1 if product else 0
    else:
        found = store.save(payload.get("items") or [], job["query"])["saved"]
    with db.write() as c:
        c.execute("UPDATE jobs SET status='done', finished=?, found=?, error=NULL WHERE id=?", (db.now(), found, job_id))
    _advance(job)
    return {"status": "done", "found": found}
