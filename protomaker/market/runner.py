"""Pekerja latar untuk tugas yang dibaca lewat Apify.

Antreannya sama dengan antrean ekstensi Chrome (tabel `jobs`), hanya pembacanya
yang berbeda. Beberapa barang dari toko yang sama digabung dalam satu kali jalan
supaya biaya mulai scraper tidak terulang untuk tiap barang.
"""

from __future__ import annotations

import threading
import time
from typing import Any

from .. import config, db
from . import apify, jobs, rows, shops

LIMIT = 3                    # scraper yang berjalan bersamaan; paket gratis Apify membolehkan lima
BATCH = 8                    # kata kunci dalam satu kali jalan

_lock = threading.Lock()
_alive: set[threading.Thread] = set()
_here = threading.local()


def wake() -> None:
    """Nyalakan pekerja kalau ada tugas. Dipanggil setelah antrean diisi."""
    if getattr(_here, "working", False):                      # tunggu satu kelompok selesai, supaya tugas berikutnya juga bisa digabung
        return
    with _lock:
        _alive.difference_update([t for t in _alive if not t.is_alive()])
        for _ in range(min(LIMIT - len(_alive), -(-_pending() // BATCH))):
            t = threading.Thread(target=_loop, daemon=True, name="apify")
            _alive.add(t)
            t.start()


def _pending() -> int:
    return db.row("SELECT COUNT(*) AS n FROM jobs WHERE status='queued' AND engine='apify'")["n"]


def idle(timeout: float = 60) -> bool:
    """Tunggu sampai semua pekerja berhenti."""
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        with _lock:
            if not any(t.is_alive() for t in _alive):
                return True
        time.sleep(0.02)
    return False


def recover() -> None:
    """Saat server dinyalakan: tugas yang terputus diulang."""
    with db.write() as c:
        c.execute("UPDATE jobs SET status='queued', started=NULL WHERE status='running' AND engine='apify'")
    wake()


def _loop() -> None:
    me = threading.current_thread()
    while True:
        batch = _claim()
        if not batch:
            with _lock:
                if not _pending():
                    _alive.discard(me)
                    return
            continue
        _here.working = True
        try:
            _work(batch)
        finally:
            _here.working = False
        wake()


def _claim() -> list[dict[str, Any]]:
    with db.write() as c:
        first = c.execute("SELECT marketplace, kind FROM jobs WHERE status='queued' AND engine='apify' ORDER BY priority DESC, created, id LIMIT 1").fetchone()
        if first is None:
            return []
        many = _scrapers(first["marketplace"], first["kind"])[0].get("many")
        found = c.execute("SELECT * FROM jobs WHERE status='queued' AND engine='apify' AND marketplace=? AND kind=? ORDER BY priority DESC, created, id LIMIT ?", (first["marketplace"], first["kind"], BATCH if many else 1)).fetchall()
        c.executemany("UPDATE jobs SET status='running', started=? WHERE id=?", [(db.now(), r["id"]) for r in found])
        return [dict(r) for r in found]


def _scrapers(market: str, kind: str) -> list[dict[str, Any]]:
    return shops.SHOPS[market]["detail" if kind == "product" else "search"]


def _work(batch: list[dict[str, Any]]) -> None:
    ids = [j["id"] for j in batch]
    stop = lambda: not db.row(f"SELECT 1 AS x FROM jobs WHERE status='running' AND id IN ({','.join('?' * len(ids))})", tuple(ids))      # noqa: E731
    try:
        found, trouble = _collect(batch, stop)
    except apify.Stopped:
        return
    except apify.NoKey as e:
        jobs.hold(batch, str(e))
        return
    except Exception as e:                                    # noqa: BLE001  satu kelompok yang gagal tidak boleh mematikan pekerja
        found, trouble = {}, str(e) if isinstance(e, apify.ApifyError) else f"{type(e).__name__}: {e}"
    if stop():
        return
    for j in batch:
        items = found.get(j["query"], [])
        if j["kind"] == "product":
            jobs.finish(j["id"], {"product": items[0]} if items else {"error": trouble or "Halaman produk tidak terbaca"})
        elif items or not trouble:
            jobs.finish(j["id"], {"items": items})
        else:
            jobs.finish(j["id"], {"error": trouble})


def _collect(batch: list[dict[str, Any]], stop) -> tuple[dict[str, list[dict]], str]:
    """Jalankan scraper utama; yang belum dapat hasil dicoba dengan scraper cadangan."""
    market, kind = batch[0]["marketplace"], batch[0]["kind"]
    want = list(dict.fromkeys(j["query"] for j in batch))
    top = config.settings()["apify"]["max_results"]
    found: dict[str, list[dict]] = {}
    trouble = ""
    for scraper in _scrapers(market, kind):
        todo = [q for q in want if not found.get(q)]
        for group in [todo] if scraper.get("many") else [[q] for q in todo]:
            if not group:
                continue
            asked = shops.fill(scraper, urls=group) if kind == "product" else shops.fill(scraper, queries=group, limit=top)
            limit = len(group) * (1 if kind == "product" else max(top, scraper.get("min", 1)))
            _note(batch, scraper["actor"])
            try:
                got = apify.run(scraper["actor"], asked, limit=limit, cap=max(0.5, round(3 * limit * scraper["usd"], 2)), stop=stop)
            except (apify.ActorError, apify.NetError) as e:
                trouble = str(e)
                continue
            items = [(rows.seed(r), rows.read(market, r)) for r in got.rows]
            if got.rows and not any(i for _, i in items):
                trouble = f"Format hasil scraper {scraper['actor']} tidak dikenali. Kolomnya: {', '.join(map(str, list(got.rows[0])[:8]))}."
                continue
            _share(found, group, items, kind)
    return found, trouble


def _share(found: dict[str, list[dict]], group: list[str], items: list[tuple[str | None, dict | None]], kind: str) -> None:
    """Bagi hasil gabungan ke kata kunci atau alamat asalnya."""
    by = {_key(q, kind): q for q in group}
    for seed, item in items:
        if item is None:
            continue
        mine = by.get(_key(item["url"], kind)) if kind == "product" else by.get(_key(seed or "", kind))
        for q in [mine] if mine else group if kind != "product" or len(group) == 1 else []:
            found.setdefault(q, []).append(item)


def _key(text: str, kind: str) -> Any:
    return (shops.shopee_ids(text) or text.rstrip("/").lower()) if kind == "product" else " ".join(text.lower().split())


def _note(batch: list[dict[str, Any]], text: str) -> None:
    with db.write() as c:
        c.executemany("UPDATE jobs SET note=? WHERE id=?", [(text, j["id"]) for j in batch])
