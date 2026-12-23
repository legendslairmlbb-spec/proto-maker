"""Memilih listing untuk seluruh daftar belanja sekaligus.

Tiap barang diambil dari toko yang didahulukan pengguna (Shopee, lalu Tokopedia,
lalu toko lain); toko berikutnya hanya dipakai kalau yang sebelumnya tidak punya.

Mengambil barang termurah satu per satu sering mahal di ongkir. Di sini biaya
barang dan ongkir per toko dijumlahkan, lalu dicari kombinasi yang totalnya
paling kecil.
"""

from __future__ import annotations

from typing import Any

from .. import config
from . import shops
from .store import candidates, cost_for, packs_for, prefer, usable

MAX_OPTIONS = 12


def _store_key(r: dict) -> tuple[str, str]:
    return (r["marketplace"], (shops.seller(r) or r["shop"] or r["url"]).strip().lower())


def _risk(r: dict) -> float:
    """Selisih kecil (rupiah) supaya penjual teruji dan barang yang bentuknya sudah dipastikan menang ketika harganya hampir sama."""
    risk = 0.0
    if (r["look"] or {}).get("verdict") != "same":
        risk += 1500
    if r["stock"] is None:
        risk += 400
    if r["rating"] is None:
        risk += 1200
    elif r["rating"] < 4.5:
        risk += 1500 * (4.5 - r["rating"])
    if (r["sold"] or 0) < 10:
        risk += 800
    return risk


def choose(lines: list[dict[str, Any]], shipping: int | None = None, locked: dict[str, int] | None = None) -> dict[str, Any]:
    """`lines`: [{component_id, qty}]. `locked`: pilihan manual pengguna {component_id: listing_id}."""
    shipping = config.settings()["cost"]["shipping_per_store"] if shipping is None else shipping
    locked = locked or {}
    options: dict[str, list[dict]] = {}
    every: dict[str, list[dict]] = {}
    spare: dict[str, list[dict]] = {}                         # semua yang layak, termasuk dari toko yang tidak didahulukan
    for line in lines:
        cid, qty = line["component_id"], line["qty"]
        found = candidates(cid)
        every[cid] = found
        ok = sorted((r for r in found if usable(r, qty)), key=lambda r: cost_for(r, qty) + _risk(r))
        spare[cid] = sorted(ok, key=lambda r: shops.rank(r["marketplace"]))
        options[cid] = [r for r in found if r["id"] == locked.get(cid)] or prefer(ok)[:MAX_OPTIONS]

    qty_of = {line["component_id"]: line["qty"] for line in lines}
    active = [cid for cid in options if options[cid]]

    def total(pick: dict[str, dict]) -> float:
        stores = {_store_key(r) for r in pick.values()}
        return sum(cost_for(r, qty_of[c]) + _risk(r) for c, r in pick.items()) + shipping * len(stores)

    def improve(pick: dict[str, dict]) -> dict[str, dict]:
        best, best_cost = dict(pick), total(pick)
        moved = True
        while moved:
            moved = False
            for cid in active:                                   # ganti satu barang
                for r in options[cid]:
                    trial = {**best, cid: r}
                    cost = total(trial)
                    if cost < best_cost - 0.5:
                        best, best_cost, moved = trial, cost, True
            for store in {_store_key(r) for c in active for r in options[c]}:   # pindahkan sebanyak mungkin ke satu toko
                trial = dict(best)
                for cid in active:
                    same = [r for r in options[cid] if _store_key(r) == store]
                    if same:
                        trial[cid] = same[0]
                cost = total(trial)
                if cost < best_cost - 0.5:
                    best, best_cost, moved = trial, cost, True
        return best

    start = {cid: options[cid][0] for cid in active}
    pick = improve(start) if start else {}

    out_lines = []
    for line in lines:
        cid, qty = line["component_id"], line["qty"]
        r = pick.get(cid)
        alternatives = [x for x in spare.get(cid, []) if r is None or x["id"] != r["id"]]
        seen = {_store_key(r)} if r else set()
        backups = []
        for x in alternatives:                                   # cadangan dari toko yang berbeda
            if _store_key(x) not in seen:
                backups.append(x)
                seen.add(_store_key(x))
            if len(backups) == 3:
                break
        out_lines.append({
            "component_id": cid, "qty": qty, "listing": r, "packs": packs_for(r, qty) if r else None,
            "cost": cost_for(r, qty) if r else None, "backups": backups, "all": every[cid],
        })

    stores: dict[tuple[str, str], dict] = {}
    for ln in out_lines:
        r = ln["listing"]
        if not r:
            continue
        s = stores.setdefault(_store_key(r), {"marketplace": r["marketplace"], "marketplace_name": r["marketplace_name"], "shop": r["shop"] or f"Toko {shops.seller(r) or ''}".strip(), "city": r["city"], "items": [], "subtotal": 0})
        s["items"].append(ln["component_id"])
        s["subtotal"] += ln["cost"]
    grouped = sorted(stores.values(), key=lambda s: -s["subtotal"])
    separate = sum(cost_for(options[c][0], qty_of[c]) for c in active) + shipping * len({_store_key(options[c][0]) for c in active})
    goods = sum(ln["cost"] or 0 for ln in out_lines)
    return {
        "lines": out_lines, "stores": grouped, "goods": goods, "shipping_each": shipping, "shipping": shipping * len(grouped),
        "saved": max(0, round(separate - goods - shipping * len(grouped))),
    }
