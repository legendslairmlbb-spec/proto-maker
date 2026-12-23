"""Menggabungkan bagian cetak dan komponen registry menjadi satu rakitan di koordinat dunia."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from build123d import Align, Box, Compound, Location, Part, Pos

from ..registry import registry
from ..spec.schema import Spec
from .mesh import Piece, tessellate
from .shapes import PALETTE, component_parts, frame

LABELS = {"body": "Badan", "cover": "Tutup belakang", "foot_left": "Kaki kiri", "foot_right": "Kaki kanan", "front": "Panel depan", "back": "Panel belakang",
          "left": "Panel kiri", "right": "Panel kanan", "top": "Panel atas", "bottom": "Panel bawah", "divider": "Sekat"}


@dataclass
class Placed:
    ref: str
    cid: str
    label: str
    face: str
    loc: Location
    solids: list[Part] = field(default_factory=list)      # bentuk sederhana untuk pemeriksaan
    extras: list[tuple[Part, str]] = field(default_factory=list)   # benda bantu, misalnya double tape di casing akrilik
    external: bool = False


def locate(rec: dict[str, Any], P: dict[str, Any]) -> Location:
    """Dari catatan parameter ke lokasi 3D. Lihat shapes.py untuk kerangka lokalnya."""
    b = P["box"]
    comp = registry.get(rec["cid"])
    m, (a, q), face, rot = comp["mount"], rec["at"], rec["face"], rec["rot"]
    kind = rec["kind"]
    outer = kind in ("snap", "nut", "flange")
    if face == "cover" or kind == "light":
        lift = rec.get("lift", 0.0)
        return frame((a, b["Do"] - b["tc"] - lift, q), (1, 0, 0), (0, -1, 0), rot)
    if face == "front":
        return frame((a, 0.0 if outer else b["tf"], q), (1, 0, 0), (0, -1, 0), rot)
    if face == "back":
        return frame((a, b["Do"] if outer else b["Do"] - b["tc"], q), (-1, 0, 0), (0, 1, 0), rot)
    half = b["Wo"] / 2
    if face == "right":
        return frame((half if outer else half - b["t"], a, q), (0, 1, 0), (1, 0, 0), rot)
    if face == "left":
        return frame((-half if outer else -half + b["t"], a, q), (0, -1, 0), (-1, 0, 0), rot)
    if face == "top":
        z = b["Ho"] if outer or kind == "surface" else b["Ho"] - b["t"]
        return frame((a, q, z - rec.get("recess", 0)), (1, 0, 0), (0, 0, 1), rot)
    return frame((a, q, 0.0 if outer else b["t"]), (1, 0, 0), (0, 0, -1), rot)


def place(P: dict[str, Any], circuit, layout: dict[str, Any]) -> list[Placed]:
    out: list[Placed] = []
    t = P["box"]["t"]
    for rec in P["components"]:
        wall = {"front": P["box"]["tf"], "back": P["box"]["tc"]}.get(rec["face"], t)
        loc = locate(rec, P)
        node = circuit.nodes.get(rec["ref"])
        label = node.label if node else registry.get(rec["cid"])["short"]
        solids = [loc * p for p, _, _ in component_parts(rec["cid"], wall, detail=False)]
        extras = []
        if P["meta"]["method"] == "laser_cut" and rec.get("lift"):
            d = registry.get(rec["cid"])["dims"]
            tape = loc * (Pos(0, 0, -rec["lift"]) * Box(d["w"] * 0.7, d["h"] * 0.7, rec["lift"], align=(Align.CENTER, Align.CENTER, Align.MIN)))
            solids.append(tape)
            extras.append((tape, "white"))
        m = registry.get(rec["cid"])["mount"]
        if P["meta"]["method"] == "laser_cut" and m["type"] == "window" and m["fix"] == "corners" and not m.get("through") and m["gap"] > 0.3:
            w, h = m["pcb"]["w"], m["pcb"]["h"]              # penahan sudut tidak bisa dipotong laser, papannya ditempel di kedua ujung
            for side in (-1, 1):
                tape = loc * (Pos(side * w * 0.43, 0, -m["gap"]) * Box(w * 0.14, h * 0.9, m["gap"], align=(Align.CENTER, Align.CENTER, Align.MIN)))
                solids.append(tape)
                extras.append((tape, "white"))
        out.append(Placed(rec["ref"], rec["cid"], label, rec["face"], loc, solids, extras))
    # Benda di luar casing diletakkan di samping kanan, hanya untuk ditampilkan.
    x = P["box"]["Wo"] / 2 + 40.0
    for ref in layout["outside"]:
        n = circuit.nodes[ref]
        d = n.comp["dims"]
        tilt = n.comp["class"] == "solar"
        if tilt:
            loc = frame((x + d["w"] / 2, P["box"]["Do"] / 2 + 10, d["h"] / 2 * 0.94), (1, 0, 0), (0, -0.94, 0.34), 0)
        else:
            loc = Location((x + d["w"] / 2, P["box"]["Do"] / 2, 0))
        out.append(Placed(ref, n.component_id, n.label, "outside", loc, [loc * p for p, _, _ in component_parts(n.component_id, 2.4, detail=False)], external=True))
        x += d["w"] + 25
    return out


def explode_offsets(P: dict[str, Any]) -> dict[str, tuple[float, float, float]]:
    """Jarak urai per lapisan, searah pemasangan: panel depan, badan, isi depan, papan, tutup, soket belakang."""
    b = P["box"]
    step = b["Wo"] * 0.62 + b["Do"] * 0.4 + 14
    return {"front_out": (0, -(b["Wo"] * 0.3 + 22), 0), "shell": (0, 0, 0), "front_in": (0, step, 0), "cover_parts": (0, step * 1.95, 0), "cover": (0, step * 1.95 + b["D"] * 0.5 + 34, 0),
            "back_out": (0, step * 1.95 + b["D"] * 0.5 + 84, 0), "right": (46, 0, 0), "left": (-46, 0, 0), "top": (0, 0, 40), "bottom": (0, 0, -40), "outside": (0, 0, 0)}


def pieces(parts: dict[str, Part], placed: list[Placed], P: dict[str, Any], spec: Spec) -> list[Piece]:
    """Benda siap render. Vektor `explode` memisahkan rakitan sepanjang arah pemasangannya."""
    b = P["box"]
    off = explode_offsets(P)
    out: list[Piece] = []
    laser = P["meta"]["method"] == "laser_cut"
    for name, part in parts.items():
        color = {"cover": spec.accent_color, "foot_left": spec.accent_color, "foot_right": spec.accent_color}.get(name, spec.body_color)
        ex = {"cover": off["cover"], "back": off["cover"], "front": (0, -b["Do"] * 0.5 - 20, 0) if laser else off["shell"], "foot_left": (0, 0, -28), "foot_right": (0, 0, -28), "left": (-46, 0, 0), "right": (46, 0, 0),
              "top": off["top"], "bottom": off["bottom"]}.get(name, off["shell"])
        out.append(Piece(name, LABELS.get(name, name), "printed", [tessellate(part, color)], ex, {"part": name}))
    for c in placed:
        wall = {"front": b["tf"], "back": b["tc"]}.get(c.face, b["t"])
        meshes = [tessellate(c.loc * p, PALETTE.get(col, col), 0.18, 0.45) for p, col, _ in component_parts(c.cid, wall, detail=True)] + [tessellate(p, PALETTE.get(col, col)) for p, col in c.extras]
        comp = registry.get(c.cid)
        kind = comp["mount"]["type"]
        if c.face == "front":
            key = "front_out" if kind in ("snap", "nut", "flange") else "cover_parts" if kind == "light" else "front_in"
        else:
            key = {"cover": "cover_parts", "back": "back_out"}.get(c.face, c.face)
        ex = off[key]
        if key == "front_out" and laser:
            ex = (0, ex[1] - b["Do"] * 0.5 - 20, 0)
        out.append(Piece(c.ref, c.label, "external" if c.external else "component", meshes, ex, {"ref": c.ref, "component_id": c.cid, "name": comp["name"]}))
    return out


def compound(parts: dict[str, Part], placed: list[Placed]) -> Compound:
    """Rakitan lengkap untuk STEP. Benda di luar casing tidak ikut."""
    kids = []
    for name, p in parts.items():
        q = Compound(p.solids())
        q.label = LABELS.get(name, name)
        kids.append(q)
    for c in placed:
        if c.external or not c.solids:
            continue
        solids = [s for p in c.solids for s in p.solids()]
        q = Compound(solids)
        q.label = f"{c.ref} {registry.get(c.cid)['short']}"
        kids.append(q)
    return Compound(children=kids, label="Rakitan")
