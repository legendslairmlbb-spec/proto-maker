"""Penyimpanan listing: simpan, cocokkan, nilai kewajaran harga, dan hitung biaya."""

from __future__ import annotations

import json
import math
import re
import statistics
from datetime import datetime
from pathlib import Path
from typing import Any

from .. import config, db
from ..registry import registry
from . import shops, sizes
from .features import extract
from .resolve import ACCEPT, Match, other_shape, refine_with_variants, resolve, score

SNAPSHOT_DIR = config.ROOT / "registry" / "snapshot"
MARKETS = shops.NAMES

URL_MAX = 2000                                                 # alamat foto yang bertanda tangan panjang; terpotong berarti mati
FIELDS = ("title", "price", "price_before", "stock", "rating", "sold", "shop", "city", "badge", "image", "preorder", "min_order", "weight_g", "description")


def _clean(item: dict[str, Any]) -> dict[str, Any] | None:
    title, market = str(item.get("title") or "").strip(), str(item.get("marketplace") or "").strip().lower()
    url = shops.tidy(market, str(item.get("url") or "")) if market in MARKETS else None
    if not title or not url:
        return None
    out: dict[str, Any] = {"marketplace": market, "url": url}
    for k in FIELDS:
        v = item.get(k)
        if k in ("price", "price_before", "stock", "sold", "min_order", "weight_g"):
            try:
                v = int(v) if v is not None else None
            except (TypeError, ValueError):
                v = None
            if v is not None and v < 0:
                v = None
        elif k == "rating":
            try:
                v = float(v) if v is not None else None
            except (TypeError, ValueError):
                v = None
        elif k == "preorder":
            v = 1 if v else 0
        elif v is not None:
            v = str(v)[: {"description": 4000, "image": URL_MAX}.get(k, 400)]
        out[k] = v
    out["min_order"] = out["min_order"] or 1
    out["variants"] = [
        {"name": str(v.get("name", ""))[:160], "selected": bool(v.get("selected")), "available": v.get("available", True) is not False}
        for v in (item.get("variants") or []) if isinstance(v, dict) and v.get("name")
    ][:60]
    out["images"] = [x for x in (item.get("images") or [out["image"]]) if isinstance(x, str) and x.startswith("https://") and len(x) <= URL_MAX][:8]
    return out


def _known(c, it: dict[str, Any]):
    """Baris lama untuk barang yang sama."""
    r = c.execute("SELECT * FROM listings WHERE url = ?", (it["url"],)).fetchone()
    ids = shops.shopee_ids(it["url"]) if r is None and it["marketplace"] == "shopee" else None
    if ids:
        r = c.execute("SELECT * FROM listings WHERE marketplace='shopee' AND (url LIKE ? OR url LIKE ?)", (f"%-i.{ids[0]}.{ids[1]}", f"%/product/{ids[0]}/{ids[1]}")).fetchone()
    return r


def save(items: list[dict], keyword: str | None = None, *, detail: bool = False, at: float | None = None) -> dict[str, int]:
    """Simpan hasil baca. `detail=True` berarti data berasal dari halaman produk (stok dan varian pasti)."""
    at = at or db.now()
    saved = new = 0
    with db.write() as c:
        for raw in items:
            it = _clean(raw)
            if it is None:
                continue
            old = _known(c, it)
            if old is None:
                cur = c.execute(
                    "INSERT INTO listings(marketplace, url, title, price, price_before, stock, rating, sold, shop, city, badge, image, preorder, min_order,"
                    " weight_g, description, variants, images, keyword, first_seen, last_checked, detail_checked)"
                    " VALUES(:marketplace,:url,:title,:price,:price_before,:stock,:rating,:sold,:shop,:city,:badge,:image,:preorder,:min_order,"
                    " :weight_g,:description,:variants,:images,:keyword,:at,:at,:detail_at)",
                    {**it, "variants": json.dumps(it["variants"], ensure_ascii=False), "images": json.dumps(it["images"]), "keyword": keyword, "at": at, "detail_at": at if detail else None},
                )
                lid = cur.lastrowid
                new += 1
            else:
                lid = old["id"]
                # Hasil pencarian tidak memuat stok/varian, jadi nilai lama dari halaman produk dipertahankan.
                merged = {k: (it[k] if it.get(k) not in (None, "", 0) or k in ("preorder",) or (detail and k == "stock") else old[k]) for k in FIELDS}
                if not detail:
                    merged["title"] = it["title"]
                    merged["min_order"] = old["min_order"] or 1
                variants = json.dumps(it["variants"], ensure_ascii=False) if it["variants"] or detail else old["variants"]
                photos = json.dumps(it["images"]) if it["images"] and (detail or len(it["images"]) >= len(json.loads(old["images"] or "[]"))) else old["images"]
                c.execute(
                    "UPDATE listings SET " + ", ".join(f"{k}=:{k}" for k in FIELDS) +
                    ", variants=:variants, images=:images, last_checked=:at, detail_checked=COALESCE(:detail_at, detail_checked), gone=0 WHERE id=:id",
                    {**merged, "variants": variants, "images": photos, "at": at, "detail_at": at if detail else None, "id": lid},
                )
            last = c.execute("SELECT price, stock FROM price_history WHERE listing_id=? ORDER BY at DESC LIMIT 1", (lid,)).fetchone()
            if last is None or last["price"] != it["price"] or (it["stock"] is not None and last["stock"] != it["stock"]):
                c.execute("INSERT INTO price_history(listing_id, at, price, stock) VALUES(?,?,?,?)", (lid, at, it["price"], it["stock"]))
            _rematch(c, lid)
            saved += 1
    return {"saved": saved, "new": new}


def _rematch(c, lid: int) -> None:
    r = c.execute("SELECT * FROM listings WHERE id=?", (lid,)).fetchone()
    variants = json.loads(r["variants"] or "[]")
    found: list[Match] = []
    for m in resolve(r["title"], registry.all(), 6):
        found.append(refine_with_variants(m, registry.get(m.component_id), variants))
    # Keputusan manusia tidak boleh ditimpa hasil otomatis.
    kept = {x["component_id"] for x in c.execute("SELECT component_id FROM matches WHERE listing_id=? AND method='user'", (lid,))}
    c.execute("DELETE FROM matches WHERE listing_id=? AND method!='user'", (lid,))
    for m in found:
        if m.component_id in kept:
            continue
        c.execute(
            "INSERT OR REPLACE INTO matches(listing_id, component_id, confidence, status, method, detail, updated) VALUES(?,?,?,?,?,?,?)",
            (lid, m.component_id, m.confidence, m.status, "rule", json.dumps(m.as_dict(), ensure_ascii=False), db.now()),
        )
    rejudge(c, lid)


def rejudge(c, lid: int) -> None:
    """Nilai ulang ukuran barang ini terhadap ukuran komponen yang sekarang dipakai gambar, dan bentuk lain yang disebut penjualnya."""
    r = c.execute("SELECT title, description, variants FROM listings WHERE id=?", (lid,)).fetchone()
    variants = json.loads(r["variants"] or "[]")
    photos = {x["component_id"]: json.loads(x["detail"]).get("sizes") for x in c.execute("SELECT component_id, detail FROM looks WHERE listing_id=?", (lid,))}
    for x in c.execute("SELECT component_id, detail FROM matches WHERE listing_id=? AND status!='reject'", (lid,)).fetchall():
        if not registry.has(x["component_id"]):
            continue
        d, comp = json.loads(x["detail"]), registry.get(x["component_id"])
        d["odd"] = other_shape(comp, r["title"], d.get("variant"), variants)
        d["size"] = sizes.judge(comp, title=r["title"], description=r["description"] or "", variant=d.get("variant"), photo=photos.get(x["component_id"]))
        c.execute("UPDATE matches SET detail=? WHERE listing_id=? AND component_id=?", (json.dumps(d, ensure_ascii=False), lid, x["component_id"]))


def set_dims(component_id: str, dims: dict[str, float], **about: str) -> dict:
    """Ubah ukuran komponen di gambar, lalu nilai ulang semua barang yang cocok dengannya."""
    got = registry.set_measured(component_id, dims, **about)
    ids = [r["listing_id"] for r in db.rows("SELECT listing_id FROM matches WHERE component_id=? AND status!='reject'", (component_id,))]
    with db.write() as c:
        for lid in ids:
            rejudge(c, lid)
    return got


def rematch_all() -> int:
    ids = [r["id"] for r in db.rows("SELECT id FROM listings")]
    with db.write() as c:
        for lid in ids:
            _rematch(c, lid)
    return len(ids)


def decide(listing_id: int, component_id: str, accept: bool) -> None:
    """Keputusan pengguna: listing ini memang (atau bukan) komponen tersebut."""
    registry.get(component_id)
    r = db.row("SELECT title FROM listings WHERE id=?", (listing_id,))
    if r is None:
        raise KeyError("Listing tidak ditemukan")
    m = score(r["title"], registry.get(component_id))
    m.confidence = 1.0 if accept else 0.0
    m.status = "accept" if accept else "reject"
    m.needs_variant = False
    m.reasons.append("dikonfirmasi oleh Anda" if accept else "ditolak oleh Anda")
    with db.write() as c:
        c.execute(
            "INSERT INTO matches(listing_id, component_id, confidence, status, method, detail, updated) VALUES(?,?,?,?,?,?,?)"
            " ON CONFLICT(listing_id, component_id) DO UPDATE SET confidence=excluded.confidence, status=excluded.status, method='user',"
            " detail=excluded.detail, updated=excluded.updated",
            (listing_id, component_id, m.confidence, m.status, "user", json.dumps(m.as_dict(), ensure_ascii=False), db.now()),
        )
        rejudge(c, listing_id)


# ---------------------------------------------------------------- membaca

def units_per_pack(component: dict, title: str) -> int:
    f = extract(title)
    if component["class"] == "wire":
        return max(1, int(f.metres or 1))
    if component["class"] in ("fastener", "consumable", "resistor", "schottky", "li_cell"):
        return f.pack
    return 1


def cost_for(listing: dict, qty: float) -> int:
    """Biaya nyata untuk jumlah yang dibutuhkan, termasuk isi per paket dan minimum pembelian."""
    packs = max(math.ceil(qty / max(1, listing["pack"])), listing.get("min_order") or 1)
    return packs * (listing["price"] or 0)


def packs_for(listing: dict, qty: float) -> int:
    return max(math.ceil(qty / max(1, listing["pack"])), listing.get("min_order") or 1)


def affiliate_url(listing: dict) -> str:
    tag = (config.settings()["market"].get("affiliate") or {}).get(listing["marketplace"], "")
    return f"{listing['url']}?{tag.lstrip('?&')}" if tag else listing["url"]


def candidates(component_id: str, *, include_review: bool = True) -> list[dict]:
    """Semua listing yang cocok untuk satu komponen, lengkap dengan penilaian kewajaran harga."""
    comp = registry.get(component_id)
    statuses = ("accept", "review") if include_review else ("accept",)
    data = db.rows(
        "SELECT l.*, m.confidence, m.status AS match_status, m.method, m.detail, k.verdict, k.method AS look_by, k.detail AS look_detail, k.at AS look_at"
        " FROM matches m JOIN listings l ON l.id = m.listing_id LEFT JOIN looks k ON k.listing_id = m.listing_id AND k.component_id = m.component_id"
        f" WHERE m.component_id = ? AND m.status IN ({','.join('?' * len(statuses))}) AND l.price IS NOT NULL AND l.price > 0",
        (component_id, *statuses),
    )
    out = []
    for r in data:
        d = json.loads(r.pop("detail"))
        r["variants"], r["images"] = json.loads(r["variants"] or "[]"), json.loads(r["images"] or "[]") or ([r["image"]] if r["image"] else [])
        seen, by, at, about = r.pop("verdict"), r.pop("look_by"), r.pop("look_at"), r.pop("look_detail")
        r["size"], r["odd"], r["look"] = d.get("size"), d.get("odd"), {**json.loads(about), "verdict": seen, "method": by, "at": at} if seen else None
        r.update(
            reasons=d.get("reasons", []), issues=d.get("issues", []), needs_variant=bool(d.get("needs_variant")), variant=d.get("variant"),
            variant_out=bool(d.get("variant_out")),
            pack=units_per_pack(comp, r["title"]), marketplace_name=MARKETS[r["marketplace"]], buy_url=affiliate_url(r),
        )
        r["unit_price"] = r["price"] / r["pack"]
        out.append(r)
    _flag_prices(comp, out)
    out.sort(key=lambda r: (r["match_status"] != "accept", bool(r["flags"]), r["needs_variant"], shops.rank(r["marketplace"]), r["unit_price"]))
    return out


USED = re.compile(r"\b(bekas|cabutan|copotan|second|seken|2nd|random|acak|campur|rentengan)\b", re.I)


def _flag_fit(r: dict) -> list[dict]:
    """Ukuran atau bentuk yang beda dari gambar. Kepastian dari pengguna mengalahkan keduanya."""
    look = r["look"] or {}
    if look.get("method") == "user":
        return [] if look["verdict"] == "same" else [{"kind": "shape", "text": "Anda menandai barang ini berbeda"}]
    out = []
    if (r["size"] or {}).get("state") == "diff":
        out.append({"kind": "size", "text": "Ukuran beda dari gambar. " + r["size"]["note"]})
    if r["odd"]:
        out.append({"kind": "shape", "text": f"Penjual menyebut bentuk lain: {r['odd']}"})
    elif look.get("verdict") == "diff":
        out.append({"kind": "shape", "text": "Bentuk di foto beda dari gambar" + (f": {'; '.join(look['differences'])}" if look.get("differences") else "")})
    return out


def _flag_prices(comp: dict, items: list[dict]) -> None:
    solid = [r["unit_price"] for r in items if r["match_status"] == "accept"]
    ref = statistics.median(solid) if len(solid) >= 3 else (comp["price"]["idr"] if comp["price"]["idr"] else None)
    for r in items:
        flags = []
        if r["stock"] == 0 or r["gone"]:
            flags.append({"kind": "out", "text": "Stok habis"})
        elif r["variant_out"]:
            flags.append({"kind": "out", "text": f"Varian {r['variant']} habis"})
        if r["preorder"]:
            flags.append({"kind": "preorder", "text": "Pre-order"})
        second = USED.search(r["title"]) or re.search(r"kondisi\W{0,3}(second|seken|bekas|2nd)", r["description"] or "", re.I)
        if second and comp["class"] not in ("wire", "fastener", "consumable"):
            flags.append({"kind": "used", "text": "Barang bekas atau spesifikasinya acak"})
        if ref and r["unit_price"] < 0.35 * ref:
            flags.append({"kind": "bait", "text": "Harga jauh di bawah pasaran, biasanya harga pancingan varian lain"})
        elif ref and r["unit_price"] > 3 * ref:
            flags.append({"kind": "high", "text": "Harga jauh di atas pasaran"})
        r["flags"] = flags + _flag_fit(r)
        r["median_price"] = ref


def usable(r: dict, qty: float = 1) -> bool:
    """Boleh dipilih otomatis: identitas pasti, ukuran dan bentuk tidak beda dari gambar, harga wajar, stok cukup atau belum diketahui."""
    if r["match_status"] != "accept" or r["needs_variant"] or any(f["kind"] in ("out", "preorder", "used", "bait", "high", "size", "shape") for f in r["flags"]):
        return False
    return r["stock"] is None or r["stock"] >= packs_for(r, qty)


def prefer(items: list[dict]) -> list[dict]:
    """Hanya barang dari toko yang paling didahulukan: Shopee, lalu Tokopedia, lalu toko lain."""
    top = min((shops.rank(r["marketplace"]) for r in items), default=None)
    return [r for r in items if shops.rank(r["marketplace"]) == top]


def availability(component_id: str, qty: float = 1) -> dict[str, Any]:
    """Ringkasan ketersediaan satu komponen untuk mesin pemilih dan tampilan."""
    comp = registry.get(component_id)
    items = candidates(component_id)
    ok = [r for r in items if usable(r, qty)]
    checked = max((r["last_checked"] for r in items), default=None)
    if ok:
        best = min(prefer(ok), key=lambda r: cost_for(r, qty))
        cost, price, state = cost_for(best, qty), best["unit_price"], "available"
    else:
        blocked = [r for r in items if r["match_status"] == "accept"]
        state = "out" if blocked and all(any(f["kind"] == "out" for f in r["flags"]) for r in blocked) else "review" if items else "unknown"
        price = comp["price"]["idr"]
        cost = round(price * qty)
    return {"state": state, "cost": int(cost), "unit_price": round(price, 1), "options": len(ok), "review": len(items) - len(ok), "last_checked": checked,
            "stock_known": any(r["stock"] is not None for r in ok)}


RULES = 3                    # dinaikkan kalau aturan pencocokan atau penilaian ukuran berubah


def upgrade() -> int:
    """Nilai ulang listing lama setelah aplikasi diperbarui."""
    if db.get_meta("rules") == RULES:
        return 0
    n = rematch_all()
    _add_checks(only_known=True)
    db.set_meta("rules", RULES)
    return n


# ---------------------------------------------------------------- snapshot awal

def seed_if_empty() -> int:
    """Isi database pertama kali dengan hasil baca Tokopedia yang disertakan, supaya aplikasi langsung berguna."""
    if db.row("SELECT 1 AS x FROM listings LIMIT 1"):
        return 0
    total = 0
    for path in sorted(SNAPSHOT_DIR.glob("tokopedia-*.txt")):
        day = path.stem.split("tokopedia-")[1][:10]
        at = datetime.fromisoformat(f"{day}T21:00:00+07:00").timestamp()
        for keyword, items in read_snapshot(path).items():
            total += save(items, keyword, at=at)["saved"]
    _add_checks()
    return total


def _add_checks(*, only_known: bool = False) -> None:
    """Pasang hasil baca halaman barang dan hasil lihat fotonya. Data yang lebih baru dan keputusan pengguna tidak ditimpa."""
    for at, items in sorted((read_checks(p) for p in SNAPSHOT_DIR.glob("*.json")), key=lambda x: x[0]):
        for it in items:
            find = lambda url=it["url"]: db.row("SELECT id, detail_checked, last_checked FROM listings WHERE url=?", (url,))      # noqa: E731
            old = find()
            if it.get("price") and (not only_known if old is None else max(old["detail_checked"] or 0, old["last_checked"]) <= at):
                save([it], detail=True, at=at)
                old = find()
            if old is None:
                continue
            with db.write() as c:
                for k in it.get("looks", []):
                    c.execute("INSERT OR IGNORE INTO looks(listing_id, component_id, verdict, method, detail, photo, at) VALUES(?,?,?,'vision',?,NULL,?)",
                              (old["id"], k["component_id"], k["verdict"], json.dumps({"seen": k["seen"], "differences": k["differences"], "sizes": [], "confidence": 0.95, "model": "Claude"}, ensure_ascii=False), at))
                rejudge(c, old["id"])


def read_checks(path: Path) -> tuple[float, list[dict]]:
    """(waktu dibaca, barang) dari satu berkas hasil periksa."""
    data = json.loads(path.read_text(encoding="utf-8"))
    if isinstance(data, dict):
        return datetime.fromisoformat(data["at"]).timestamp(), data["items"]
    return datetime.fromisoformat(f"{path.stem[-10:]}T21:10:00+07:00").timestamp(), data


def read_snapshot(path: Path) -> dict[str, list[dict]]:
    out: dict[str, list[dict]] = {}
    key = ""
    num = lambda s: int(s) if s else None  # noqa: E731
    for line in path.read_text(encoding="utf-8").splitlines():
        if not line or line.startswith("#"):
            continue
        if line.startswith("@"):
            key = line[1:].strip()
            out[key] = []
            continue
        title, price, before, rating, sold, shop, city, slug, pre = line.split("¦")
        out[key].append({
            "marketplace": "tokopedia", "title": title, "price": num(price), "price_before": num(before), "rating": float(rating) if rating else None,
            "sold": num(sold), "shop": shop or None, "city": city or None, "url": f"https://www.tokopedia.com/{slug}", "preorder": pre == "1",
        })
    return out


__all__ = ["ACCEPT", "MARKETS", "affiliate_url", "availability", "candidates", "cost_for", "decide", "packs_for", "prefer", "rejudge", "rematch_all", "save", "seed_if_empty", "set_dims", "upgrade", "usable"]
