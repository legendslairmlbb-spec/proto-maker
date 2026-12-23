"""Apakah barang di toko sama dengan yang digambar? Menggabungkan ukuran, bentuk, dan keputusan pengguna."""

from __future__ import annotations

from typing import Any

from .. import db
from ..registry import measures
from . import photo, store


def of(component: dict[str, Any], listing: dict[str, Any]) -> dict[str, Any] | None:
    """Status satu barang terpilih, atau None kalau komponennya tidak memengaruhi casing.

    state: ok (sama) | diff (beda) | todo (belum pasti, `todo` menyebut yang kurang)
    """
    if not measures(component):
        return None
    size = listing.get("size") or {"state": "missing", "rows": [], "note": "Penjual tidak menulis ukurannya."}
    seen = listing.get("look")
    shape = {"state": seen["verdict"] if seen else "none", "by": seen["method"] if seen else None, "seen": (seen or {}).get("seen", ""), "differences": (seen or {}).get("differences", []), "at": seen["at"] if seen else None}
    odd = listing.get("odd")
    if odd and shape["by"] != "user":                         # kata penjual lebih pasti daripada penilaian foto
        shape = {**shape, "state": "diff", "by": "text", "seen": "", "differences": [odd], "at": None}
    out = {"size": size, "shape": shape, "todo": []}
    if seen and seen["method"] == "user":
        same = seen["verdict"] == "same"
        return {**out, "state": "ok" if same else "diff", "text": "Anda sudah memastikan barang ini sama." if same else "Anda menandai barang ini berbeda."}
    if size["state"] == "diff" or shape["state"] == "diff":
        why = [size["note"]] if size["state"] == "diff" else []
        if shape["state"] == "diff":
            why.append(f"Penjual menyebut bentuk lain: {odd}." if odd else "Bentuk di foto beda" + (f": {'; '.join(shape['differences'])}." if shape["differences"] else "."))
        return {**out, "state": "diff", "text": " ".join(why)}
    measured = component["dims_source"] == "measured"
    if size["state"] not in ("same", "type") and not measured:
        out["todo"].append("size")
    if shape["state"] != "same":
        out["todo"].append("shape")
    if not out["todo"]:
        return {**out, "state": "ok", "text": f"Bentuknya sama. {size['note']}" if size.get("low") else "Ukuran dan bentuknya sama dengan gambar."}
    say = {"none": "Fotonya belum diperiksa.", "unsure": "Bentuknya belum jelas dari foto."}
    return {**out, "state": "todo", "text": " ".join(([size["note"]] if "size" in out["todo"] else []) + ([say[shape["state"]]] if "shape" in out["todo"] else []))}


def decide(listing_id: int, component_id: str, same: bool | None) -> None:
    """Keputusan pengguna setelah melihat barangnya. None membatalkan keputusan."""
    if db.row("SELECT 1 AS x FROM matches WHERE listing_id=? AND component_id=?", (listing_id, component_id)) is None:
        raise KeyError("Barang ini tidak cocok dengan komponen itu")
    if same is None:
        with db.write() as c:
            c.execute("DELETE FROM looks WHERE listing_id=? AND component_id=? AND method='user'", (listing_id, component_id))
            store.rejudge(c, listing_id)
        return
    old = photo.saved(listing_id, component_id) or {}
    photo.save(listing_id, component_id, "same" if same else "diff", "user", {k: old[k] for k in ("seen", "differences", "sizes", "confidence", "model") if k in old}, old.get("photo"))
