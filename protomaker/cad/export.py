"""Menulis semua berkas satu versi desain: STEP, STL, GLB, DXF laser, gambar teknik, dan gambar langkah."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Callable

from build123d import Axis, Compound, Pos, export_step

from ..registry import registry
from .assembly import LABELS, compound
from .engine import Design, topology
from .mesh import Piece, tessellate, write_glb, write_stl
from .render import Style, render, save
from .shapes import component_parts

SAFE = {"body": "badan", "cover": "tutup-belakang", "foot_left": "kaki-kiri", "foot_right": "kaki-kanan", "front": "panel-depan", "back": "panel-belakang", "left": "panel-kiri", "right": "panel-kanan",
        "top": "panel-atas", "bottom": "panel-bawah", "divider": "sekat"}


def print_pose(part, name: str, method: str):
    """Putar ke arah cetak dan letakkan tepat di atas meja, terpusat."""
    rx, ry = topology(method).PRINT_ROTATION.get(name, (0, 0))
    q = part
    if rx:
        q = q.rotate(Axis.X, rx)
    if ry:
        q = q.rotate(Axis.Y, ry)
    b = q.bounding_box()
    return Pos(-(b.min.X + b.max.X) / 2, -(b.min.Y + b.max.Y) / 2, -b.min.Z) * q


def solids(d: Design, out: Path) -> list[dict[str, Any]]:
    files = []
    asm = compound(d.parts, d.placed)
    (out / "3d").mkdir(parents=True, exist_ok=True)
    export_step(asm, str(out / "3d" / "rakitan.step"))
    files.append({"path": "3d/rakitan.step", "label": "Rakitan lengkap", "kind": "STEP"})
    for name, part in d.parts.items():
        stem = SAFE.get(name, name)
        export_step(part, str(out / "3d" / f"{stem}.step"))
        files.append({"path": f"3d/{stem}.step", "label": LABELS.get(name, name), "kind": "STEP"})
        if d.rules["method"] == "3d_print":
            write_stl(out / "cetak" / f"{stem}.stl", tessellate(print_pose(part, name, d.rules["method"]), "#cccccc", 0.05, 0.2))
            files.append({"path": f"cetak/{stem}.stl", "label": f"{LABELS.get(name, name)}, siap cetak", "kind": "STL"})
    return files


def component_step(cid: str, path: Path) -> None:
    """Representasi `.STEP` sederhana satu komponen registry."""
    parts = component_parts(cid, 2.4, detail=False)
    kids = [s for p, _, _ in parts for s in p.solids()]
    if not kids:
        raise ValueError("Komponen ini tidak punya bentuk 3D")
    c = Compound(kids)
    c.label = registry.get(cid)["name"]
    path.parent.mkdir(parents=True, exist_ok=True)
    export_step(c, str(path))


def laser_dxf(d: Design, path: Path) -> dict[str, float]:
    """Semua panel berjajar di lembar, garis potong sudah digeser setengah lebar potongan laser."""
    from build123d import GeomType, offset

    from .sheet import DXF_COLOR, new_dxf
    from .topologies.box_laser import panels
    k = d.rules["kerf"] / 2
    doc = new_dxf()
    msp = doc.modelspace()
    _ = DXF_COLOR
    x = y = row = 0.0
    width = d.rules["bed"][0]
    cut = area = 0.0
    for name, sk in panels(d.P).items():
        face = sk.faces()[0]
        b = face.bounding_box()
        w, h = b.size.X + 2 * k, b.size.Y + 2 * k
        if x and x + w > width - 5:
            x, y, row = 0.0, y + row + 6, 0.0
        ox, oy = x - b.min.X + k + 5, y - b.min.Y + k + 5
        grown = offset(face, amount=k) if k else face
        for f in grown.faces():
            area += f.area / 100
            for wire in [f.outer_wire(), *f.inner_wires()]:
                cut += wire.length / 1000
                edges = wire.order_edges()
                if len(edges) == 1 and edges[0].geom_type == GeomType.CIRCLE:
                    c = edges[0].arc_center
                    msp.add_circle((c.X + ox, c.Y + oy), edges[0].radius, dxfattribs={"layer": "POTONG"})
                    continue
                pts = []
                for e in edges:
                    n = 1 if e.geom_type == GeomType.LINE else max(4, int(e.length / 0.8))
                    pts += [((e @ (i / n)).X + ox, (e @ (i / n)).Y + oy) for i in range(n)]
                msp.add_lwpolyline(pts, close=True, dxfattribs={"layer": "POTONG"})
        msp.add_text(LABELS[name], height=4, dxfattribs={"layer": "GORES"}).set_placement((x + 9, y + h + 7))
        x += w + 6
        row = max(row, h + 10)
    path.parent.mkdir(parents=True, exist_ok=True)
    doc.saveas(path)
    return {"cut_m": round(cut, 2), "area_cm2": round(area, 1)}


SOLID_VIEWS = {"iso": (-34, 22), "front": (0, 0), "right": (90, 0), "back": (180, 0), "top": (0, 90)}


def images(d: Design, pieces: list[Piece], out: Path, say: Callable[[str], None] = lambda _t: None) -> dict[str, str]:
    """Gambar untuk sampul, kritik visual, dan laporan."""
    inside = [p for p in pieces if p.kind != "external"]
    made = {}
    for name, (az, el) in SOLID_VIEWS.items():
        save(render(inside, azimuth=az, elevation=el, size=(720, 720)), out / "gambar" / f"{name}.png")
        made[name] = f"gambar/{name}.png"
    fan = next((r for r in d.P["components"] if r["kind"] == "fan"), None)
    x = float(fan["at"][0]) + 0.5 if fan else 0.5
    save(render(inside, azimuth=62, elevation=12, size=(720, 720), section=((1.0, 0.0, 0.0), x)), out / "gambar" / "section.png")
    made["section"] = "gambar/section.png"
    save(render(inside, azimuth=-52, elevation=22, size=(1200, 760), explode=1.0), out / "gambar" / "exploded.png")
    made["exploded"] = "gambar/exploded.png"
    save(render(inside, azimuth=-34, elevation=20, size=(960, 960), background=None, margin=0.05), out / "gambar" / "cover.png")
    made["cover"] = "gambar/cover.png"
    return made


def step_images(guide: dict[str, Any], pieces: list[Piece], out: Path) -> None:
    by = {p.name: p for p in pieces if p.kind != "external"}
    for i, s in enumerate(guide["steps"], 1):
        im = s.get("image")
        if not im:
            continue
        show = [by[n] for n in im["show"] if n in by]
        if not show:
            s["image"] = None
            continue
        ghost, focus = set(im.get("ghost") or []), set(im.get("focus") or [])
        dim = bool(focus) and len(focus) < len(show)
        styles = {}
        for p in show:
            if p.name in ghost:
                styles[p.name] = Style(alpha=0.32)
            elif dim and p.name not in focus:
                styles[p.name] = Style(color="#d9dad6" if p.kind == "printed" else None)
        path = f"gambar/langkah-{i:02d}.png"
        save(render(show, azimuth=im["az"], elevation=im["el"], size=(960, 640), styles=styles, explode=im.get("explode", 0.0), background="#ffffff"), out / path)
        s["image"] = {"src": path, "alt": s["title"]}


def viewer(pieces: list[Piece], out: Path) -> str:
    write_glb(out / "3d" / "tampilan.glb", pieces)
    return "3d/tampilan.glb"


def write_json(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
