"""Loop desain tertutup: tata letak -> parameter -> CAD -> verifikasi -> koreksi -> ulang.

Koreksi selalu berupa perubahan aturan (`tweak`), bukan tambalan pada geometri,
sehingga putaran berikutnya menghitung ulang semuanya dari awal. Bila casing
tidak muat sama sekali, komponen yang lebih kecil diminta lewat `replan`.
"""

from __future__ import annotations

import inspect
import time
from dataclasses import dataclass, field
from typing import Any, Callable

from ..circuit.graph import from_dict
from ..registry import registry
from ..spec.schema import Spec
from . import sandbox
from .assembly import Placed, place
from .layout import LayoutError, solve
from .params import make
from .rules import rules_for
from .topologies import box, box_laser
from .verify import num, verify

MAX_ROUNDS = 8


class DesignError(ValueError):
    def __init__(self, message: str, rounds: list[dict] | None = None) -> None:
        super().__init__(message)
        self.rounds = rounds or []


@dataclass
class Design:
    spec: Spec
    plan: dict[str, Any]
    circuit: Any
    rules: dict[str, Any]
    layout: dict[str, Any]
    P: dict[str, Any]
    parts: dict[str, Any]
    placed: list[Placed]
    verdict: dict[str, Any]
    tweak: dict[str, Any]
    code: str
    custom: bool
    rounds: list[dict[str, Any]] = field(default_factory=list)
    swaps: list[dict[str, Any]] = field(default_factory=list)
    critique: dict[str, Any] | None = None


def standard_code(method: str) -> str:
    """Satu berkas kode desain yang berdiri sendiri, siap disalin ke proyek dan diubah."""
    src = inspect.getsource(box)
    if method != "laser_cut":
        return src
    extra = inspect.getsource(box_laser).split('"""', 2)[2].replace("from __future__ import annotations\n", "").replace("from .box import outline, prism, slots\n", "")
    return src.split("# ------------------------------------------------------------------ badan")[0].rstrip() + "\n\n\n# ------------------------------------------------------------------ panel laser\n" + extra.lstrip()


def topology(method: str):
    return box_laser if method == "laser_cut" else box


def _apply(fix: dict[str, Any], tweak: dict[str, Any], r: dict[str, Any], depth: float) -> str | None:
    """Terjemahkan usulan verifikator ke perubahan aturan. Hasil: kalimat untuk log, atau None bila sudah mentok."""
    op = fix["op"]
    laser = r["method"] == "laser_cut"
    if op == "feet" and not laser:
        ext = fix["ext"]
        if ext > 46:
            return None
        tweak["feet_h"], tweak["x_feet_ext"] = 12.0, ext
        return f"Kaki dipasang, menonjol {num(ext)} mm ke depan dan ke belakang"
    if op in ("feet", "deeper"):
        by = fix.get("by", 9.0)
        if r["extra_depth"] + by > 45:
            return None
        tweak["extra_depth"] = r["extra_depth"] + by          # jumlah yang sudah ditambahkan, supaya ada batasnya
        tweak["min_depth"] = round(depth + by, 2)              # dihitung dari rongga yang sekarang, bukan dari kebutuhan minimalnya
        return f"Casing diperdalam {num(by)} mm"
    if op == "thicker":
        if r["wall"] + fix["by"] > 5:
            return None
        for k in ("wall", "front", "cover"):
            tweak[k] = round(r[k] + fix["by"], 2)
        return f"Dinding ditebalkan menjadi {num(tweak['wall'])} mm"
    if op == "open_grille":
        bar, gap = max(r["min_bar"], r["grille_bar"] - 0.4), min(6.6, r["grille_gap"] + 0.4)
        if bar == r["grille_bar"] and gap == r["grille_gap"]:
            return None
        tweak["grille_bar"], tweak["grille_gap"] = round(bar, 2), round(gap, 2)
        return f"Gril dilonggarkan: batang {num(bar)} mm, celah {num(gap)} mm"
    if op == "tighter_grille":
        if r["grille_gap"] <= 3.2:
            return None
        tweak["grille_gap"] = round(r["grille_gap"] - 0.8, 2)
        return f"Celah gril dirapatkan menjadi {num(tweak['grille_gap'])} mm"
    if op == "looser":
        if r["wire_gap"] >= 9:
            return None
        tweak["wire_gap"] = r["wire_gap"] + 1.5
        return "Jarak antar komponen diperlebar 1,5 mm"
    if op == "smaller" and r["handle_h"]:
        tweak["handle_h"] = 0.0
        return "Pegangan dihilangkan supaya ukurannya masuk"
    return None


def _smaller(plan: dict[str, Any]) -> dict[str, Any] | None:
    """Usulan penggantian ketika casing tidak muat: kipas lebih kecil, lalu sel lebih sedikit."""
    ch = plan["choice"]
    if ch.get("fan"):
        size = registry.get(ch["fan"])["spec"]["size_mm"]
        if any(c["spec"]["size_mm"] < size for c in registry.by_class("dc_fan")):
            return {"avoid": {c["id"] for c in registry.by_class("dc_fan") if c["spec"]["size_mm"] >= size}, "text": f"Kipas {size} mm tidak muat"}
    if ch.get("arch") == "battery" and ch.get("cells", 1) > 1:
        return {"cells": {4: 2, 2: 1}[ch["cells"]], "text": f"Holder {ch['cells']} sel tidak muat"}
    return None


def build_parts(code: str | None, P: dict[str, Any]) -> dict[str, Any]:
    return sandbox.run(code, P) if code else topology(P["meta"]["method"]).build(P)


def design(spec: Spec, plan: dict[str, Any], *, tweak: dict[str, Any] | None = None, code: str | None = None, replan: Callable[..., dict | None] | None = None,
           on_step: Callable[[str], None] | None = None) -> Design:
    """Jalankan loop sampai semua pemeriksaan wajib lulus atau batas putaran tercapai."""
    say = on_step or (lambda _t: None)
    tweak = dict(tweak or {})
    rounds: list[dict[str, Any]] = []
    swaps: list[dict[str, Any]] = []
    changes: list[str] = []
    avoid: set[str] = set()
    best: Design | None = None
    tried: dict[tuple[str, str], float | None] = {}
    for n in range(1, MAX_ROUNDS + 1):
        t0 = time.time()
        circuit = from_dict(plan["circuit"])
        r = rules_for(spec, tweak)
        say(f"Putaran {n}: menata letak komponen")
        try:
            layout = solve(circuit, spec, r)
        except LayoutError as e:
            rounds.append({"round": n, "changes": changes, "ok": False, "failed": [{"title": "Tata letak", "detail": str(e)}], "seconds": round(time.time() - t0, 1)})
            changes = []
            if r["handle_h"] > 26:
                tweak["handle_h"] = 26.0
                changes = ["Pegangan dipendekkan menjadi 26 mm"]
                continue
            hint = _smaller(plan) if replan else None
            if not hint and r["handle_h"]:
                tweak["handle_h"] = 0.0
                changes = ["Pegangan dihilangkan supaya ukurannya masuk"]
                continue
            if not hint:
                raise DesignError(f"{e}. Longgarkan batas ukuran, atau kurangi fungsinya.", rounds) from None
            avoid |= hint.get("avoid", set())
            new = replan(avoid=avoid, cells=hint.get("cells"))
            if not new or new["choice"] == plan["choice"]:
                raise DesignError(f"{e}, dan tidak ada komponen pengganti yang lebih kecil. Longgarkan batas ukuran, atau kurangi fungsinya.", rounds) from None
            before, after = {x["slot"]: x for x in plan["slots"]}, {x["slot"]: x for x in new["slots"]}
            for slot in after:
                if slot in before and (before[slot]["component_id"], before[slot]["qty"]) != (after[slot]["component_id"], after[slot]["qty"]):
                    a, b = before[slot]["component_id"], after[slot]["component_id"]
                    swaps.append({"slot": slot, "label": after[slot]["label"], "from": a, "to": b, "reason": hint["text"]})
            changes = [hint["text"] + ", diganti " + ", ".join(sorted({registry.get(s["to"])["short"] for s in swaps[-6:]}))]
            plan = new
            tweak.pop("handle_h", None)
            continue
        P = make(spec, layout, r)
        say(f"Putaran {n}: membangun model 3D")
        parts = build_parts(code, P)
        placed = place(P, circuit, layout)
        say(f"Putaran {n}: memeriksa geometri")
        v = verify(spec, P, parts, placed, r, topology(r["method"]).PRINT_ROTATION)
        failed = [c for c in v["checks"] if c["status"] == "fail"]
        rounds.append({"round": n, "changes": changes, "ok": v["ok"], "failed": [{"title": c["title"], "detail": c["detail"]} for c in failed], "size": v["facts"]["size"], "seconds": round(time.time() - t0, 1)})
        d = Design(spec, plan, circuit, r, layout, P, parts, placed, v, dict(tweak), code or standard_code(r["method"]), bool(code), rounds, swaps)
        if best is None or len(failed) <= best.verdict["counts"]["fail"]:
            best = d
        todo = failed or [c for c in v["checks"] if c["status"] == "warn" and (c["fix"] or {}).get("op") == "looser" and n <= 3]
        if not todo:
            break
        changes = []
        for c in todo:
            if not c["fix"]:
                continue
            key = (c["id"], c["fix"]["op"])
            if key in tried and c["value"] is not None and tried[key] is not None and abs(c["value"] - tried[key]) < 0.15 * max(abs((c["limit"] or 0) - tried[key]), 0.2):
                continue                                      # koreksi yang sama sudah dicoba dan hampir tidak mendekati batasnya
            tried[key] = c["value"]
            text = _apply(c["fix"], tweak, r, layout["D"])
            if text:
                changes.append(text)
        if not changes:
            break
    assert best is not None
    best.rounds, best.swaps = rounds, swaps
    return best
