"""Usulan hemat: ganti satu hal, hitung ulang semuanya, laporkan selisih harga dan akibatnya."""

from __future__ import annotations

from typing import Any

from ..circuit.validate import num
from ..market.picker import choose
from ..registry import registry
from ..spec.schema import Spec
from .planner import PlanError, plan


def total_of(p: dict[str, Any]) -> int:
    picked = choose(p["lines"])
    rest = sum(registry.get(x["component_id"])["price"]["idr"] * x["qty"] for x in picked["lines"] if not x["listing"])
    return round(picked["goods"] + picked["shipping"] + rest)


def _effect(old: dict[str, Any], new: dict[str, Any]) -> str:
    a, b = old["validation"]["facts"], new["validation"]["facts"]
    out = []
    for key, label in (("runtime_h", "lama menyala"), ("solar_hours_day", "tambahan dari matahari")):
        if a.get(key) and b.get(key) and abs(a[key] - b[key]) >= 0.2:
            out.append(f"{label} {'turun' if b[key] < a[key] else 'naik'} dari {num(a[key], 1)} ke {num(b[key], 1)} jam")
    known = {c["id"] for c in old["validation"]["checks"] if c["status"] == "warn"}
    out += [c["title"].lower() + " perlu perhatian" for c in new["validation"]["checks"] if c["status"] == "warn" and c["id"] not in known]
    return "; ".join(out)


def suggest(spec: Spec, current: dict[str, Any], fixed: dict[str, str], avoid: set[str], cells: int | None) -> list[dict[str, Any]]:
    base = total_of(current)
    ch = current["choice"]
    # Hal lain ditahan tetap, supaya akibat yang ditampilkan murni dari satu perubahan itu.
    hold = {**fixed, **{k: ch[k] for k in ("fan", "mcu", "solar", "boost") if ch.get(k)}}
    n = ch.get("cells", 1) if ch["arch"] == "battery" else cells
    trials: list[tuple[str, dict[str, str], int | None]] = []
    for s in current["slots"]:
        if s["slot"] not in ("fan", "solar", "boost", "boost5", "mcu", "charger", "display"):
            continue
        for o in s["options"]:
            if s["slot"] == "fan" and registry.get(o)["spec"]["size_mm"] < 0.65 * registry.get(s["component_id"])["spec"]["size_mm"]:
                continue                                      # kipas yang jauh lebih kecil bukan pengganti yang jujur
            trials.append((f"{s['label']}: ganti ke {registry.get(o)['short']}", {**hold, s["slot"]: o}, n))
    if ch["arch"] == "battery" and n > 1:
        trials.append((f"Baterai: cukup {n // 2} sel", hold, n // 2))
    out = []
    for text, fx, n_cells in trials:
        try:
            p = plan(spec, fixed=fx, avoid=avoid, cells=n_cells)
        except PlanError:
            continue
        saves = base - total_of(p)
        if saves >= 2000 and p["validation"]["ok"] and not p["missing"]:
            out.append({"text": text, "saves": saves, "effect": _effect(current, p), "fixed": fx, "cells": n_cells})
    return sorted(out, key=lambda x: -x["saves"])[:3]
