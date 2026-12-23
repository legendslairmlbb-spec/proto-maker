"""Daftar belanja akhir: elektronik dari rangkaian, baut dan bahan dari hasil CAD, harga dari listing toko."""

from __future__ import annotations

import csv
import io
import math
from typing import Any

from .. import config
from ..market import fit, store
from ..market.picker import choose
from ..plan.planner import GROUPS, SLOTS
from ..registry import registry
from ..spec.schema import Spec
from .wires import metres

OWNED = {"filament-petg", "filament-pla", "sheet-acrylic-3mm", "wire-awg22", "wire-awg26", "heatshrink-3mm", "cable-tie-100"}     # bahan yang sering sudah ada di bengkel


def hardware(P: dict[str, Any], spec: Spec, nodes: list[dict[str, Any]], wires: list[dict[str, Any]], prints: dict[str, Any], sheet_area_cm2: float = 0.0) -> list[dict[str, Any]]:
    """Baut, kabel, dan bahan yang dibutuhkan oleh geometri yang benar-benar dihasilkan."""
    lines: dict[str, dict[str, Any]] = {}

    def put(cid: str, qty: float, use: str) -> None:
        ln = lines.setdefault(cid, {"component_id": cid, "qty": 0, "uses": []})
        ln["qty"] += qty
        if use not in ln["uses"]:
            ln["uses"].append(use)

    laser = P["meta"]["method"] == "laser_cut"
    for r in P["components"]:
        c = registry.get(r["cid"])
        m = c["mount"]
        if r["kind"] == "fan":
            put("bolt-m4x35" if c["dims"]["d"] >= 20 else "bolt-m3x20", 4, "memasang kipas")
        elif m.get("fix") == "posts":
            put("bolt-m25x16" if laser else "screw-m25x8", 4, f"memasang {c['short']}")
        elif r["kind"] == "holder":
            put("cable-tie-100", 2, "mengikat holder baterai")
        elif r["kind"] == "flange" and laser:                 # di casing cetak dipakai dua sekrup kecil bawaan servonya
            put("bolt-m2x10", 2, f"memasang {c['short']}")
    if any(c["slot"] == "solar_jack" for c in nodes):
        put("plug-dc-5521", 1, "ujung kabel panel surya")
    put("cable-tie-100", 4, "merapikan kabel")
    if laser:
        put("bolt-m3x16", 4, "memasang panel belakang")
    else:
        put("screw-m3x10", 4, "memasang tutup belakang")
    if P["feet"]:
        put("bolt-m3x16", 4, "memasang kaki")
    elif spec.pose == "standing":
        put("rubber-feet", 4, "alas supaya tidak licin")
    for awg, m in sorted(metres(wires).items()):
        put(f"wire-awg{awg}", max(1, math.ceil(m - 0.08)), "sambungan antar komponen")      # cadangannya sudah 20%, jadi lebih beberapa senti tidak perlu semeter lagi
    put("heatshrink-3mm", 1, "membungkus sambungan solder")
    if laser:
        put("sheet-acrylic-3mm", max(1, math.ceil(sheet_area_cm2 * 1.3 / 1800)), "panel casing")
    else:
        grams = sum(p["mass_g"] for p in prints.values()) * config.settings()["cost"]["print_waste"]
        put("filament-petg" if spec.material == "PETG" else "filament-pla", round(grams / 1000, 3), "casing cetak 3D")
    return list(lines.values())


def build(lines: list[dict[str, Any]], spec: Spec, slot_of: dict[str, str], locked: dict[str, int] | None = None, owned: set[str] | None = None) -> dict[str, Any]:
    """Pilih listing untuk semua baris sekaligus, lalu susun BOM dan kelompok toko.

    `owned`: komponen yang ditandai pengguna sudah punya, tidak dihitung ke belanja.
    """
    owned = owned or set()
    material = [ln for ln in lines if ln["component_id"].startswith("filament")]
    buy = [ln for ln in lines if ln["component_id"] not in owned and ln not in material]
    picked = choose(buy, locked=locked)
    by = {x["component_id"]: x for x in picked["lines"]}
    order = {k: i for i, k in enumerate(SLOTS)}
    rows = []
    for ln in lines:
        cid = ln["component_id"]
        c = registry.get(cid)
        p = by.get(cid)
        listing = p["listing"] if p else None
        slot = slot_of.get(cid)
        group = SLOTS[slot][1] if slot else ("mechanical" if cid.startswith(("filament", "sheet")) else "hardware")
        est = c["price"]["idr"] * ln["qty"]
        if cid.startswith("filament"):
            est = round(ln["qty"] * c["price"]["idr"])
            grams = ln["qty"] * 1000
            qty_text = f"{grams:.0f} g"
        elif c["class"] == "wire" or cid.startswith("heatshrink"):
            qty_text = f"{ln['qty']:g} m"
        else:
            qty_text = f"{ln['qty']:g}"
        rows.append({
            "component_id": cid, "name": c["name"], "short": c["short"], "class": c["class"], "group": group, "group_label": GROUPS[group], "slot": slot, "slot_label": SLOTS[slot][0] if slot else None,
            "qty": ln["qty"], "qty_text": qty_text, "uses": ln.get("uses", []), "owned": cid in owned, "often_owned": cid in OWNED,
            "listing": slim(listing), "packs": p["packs"] if p else None, "cost": 0 if cid in owned else (p["cost"] if p and p["cost"] is not None else round(est)),
            "price_basis": "owned" if cid in owned else "listing" if listing else c["price"]["basis"], "unit_price": round(listing["unit_price"], 1) if listing else c["price"]["idr"],
            "backups": [slim(b, cost=store.cost_for(b, ln["qty"])) for b in (p["backups"] if p else [])], "candidates": len(p["all"]) if p else 0,
            "locked": bool(locked and cid in locked and listing and listing["id"] == locked[cid]), "fit": fit.of(c, listing) if listing else None,
        })
    rows.sort(key=lambda r: (list(GROUPS).index(r["group"]), order.get(r["slot"], 99), r["name"]))
    listed = sum(r["cost"] for r in rows if r["price_basis"] == "listing")
    guess = sum(r["cost"] for r in rows if r["price_basis"] not in ("listing", "owned"))
    total = listed + guess + picked["shipping"]
    checked = [r["listing"]["last_checked"] for r in rows if r["listing"]]
    return {
        "rows": rows, "stores": picked["stores"], "goods_listed": listed, "goods_estimated": guess, "shipping": picked["shipping"], "shipping_each": picked["shipping_each"], "shipping_saved": picked["saved"],
        "total": total, "budget": spec.budget, "over_budget": max(0, total - spec.budget) if spec.budget else 0,
        "unpriced": [r["component_id"] for r in rows if r["price_basis"] not in ("listing", "owned") and not r["component_id"].startswith("filament")],
        "oldest_check": min(checked) if checked else None, "newest_check": max(checked) if checked else None,
    }


FIELDS = ("id", "marketplace", "marketplace_name", "title", "shop", "city", "price", "price_before", "stock", "rating", "sold", "buy_url", "url", "last_checked", "pack", "min_order", "variant", "confidence", "unit_price", "image", "images")


def slim(r: dict[str, Any] | None, **extra: Any) -> dict[str, Any] | None:
    return {**{k: r.get(k) for k in FIELDS}, "flags": r.get("flags", []), **extra} if r else None


def to_csv(bom: dict[str, Any]) -> str:
    """CSV dengan pemisah titik koma dan BOM UTF-8 supaya langsung rapi di Excel berbahasa Indonesia."""
    buf = io.StringIO()
    w = csv.writer(buf, delimiter=";", lineterminator="\r\n")
    w.writerow(["Kelompok", "Fungsi", "Komponen", "Jumlah", "Toko", "Marketplace", "Judul listing", "Varian", "Paket dibeli", "Harga satuan paket", "Total", "Dasar harga", "Kecocokan dengan gambar", "Tautan", "Tautan cadangan"])
    basis = {"listing": "Listing toko", "market": "Perkiraan dari harga pasar", "estimate": "Perkiraan", "owned": "Sudah punya"}
    for r in bom["rows"]:
        x = r["listing"] or {}
        w.writerow([r["group_label"], r["slot_label"] or ", ".join(r["uses"]), r["name"], r["qty_text"], x.get("shop", ""), x.get("marketplace_name", ""), x.get("title", ""), x.get("variant") or "", r["packs"] or "",
                    x.get("price", ""), r["cost"], basis.get(r["price_basis"], r["price_basis"]), (r.get("fit") or {}).get("text", ""), x.get("buy_url", ""), " ".join(b["buy_url"] for b in r["backups"])])
    w.writerow([])
    w.writerow(["", "", "Perkiraan ongkir", f"{len(bom['stores'])} toko", "", "", "", "", "", "", bom["shipping"]])
    w.writerow(["", "", "Total", "", "", "", "", "", "", "", bom["total"]])
    return "\ufeff" + buf.getvalue()
