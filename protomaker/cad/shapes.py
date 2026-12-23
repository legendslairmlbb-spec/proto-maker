"""Bentuk 3D sederhana untuk komponen registry.

Kerangka lokal: u ke kanan (X), v ke atas (Y), n keluar dari bidang pasang (Z).
"""

from __future__ import annotations

import math
from functools import lru_cache

from build123d import Align, Axis, Box, Circle, Cone, Cylinder, Location, Part, Plane, Polygon, Pos, Rectangle, RectangleRounded, RegularPolygon, Rot, Solid, extrude

from ..registry import registry

PALETTE = {
    "pcb_blue": "#1f5fa8", "pcb_green": "#2e7d4f", "pcb_black": "#26282b", "pcb_red": "#b23a35", "metal": "#b9bdc1", "black": "#1f2123", "dark": "#33363a",
    "chip": "#17181a", "white": "#eceae4", "red": "#c8372d", "gold": "#c9a24a", "cell": "#3d8f7c", "glass": "#10151b", "solar": "#16233f",
    "yellow": "#f1c84b", "orange": "#e07b1f", "blue": "#2a66b8", "lcd": "#8fae3f", "fan": "#2b2e31", "blade": "#3a3e42",
    "tan": "#d9bd8f", "brown": "#7a4a24", "violet": "#7a57c2", "ice": "#cfe0e6",
}
CMIN = (Align.CENTER, Align.CENTER, Align.MIN)


def _cyl(axis: str, d: float, h: float, at) -> Part:
    u, v, n = at
    if axis == "n":
        return Pos(u, v, n) * Cylinder(d / 2, h, align=CMIN)
    c = Cylinder(d / 2, h)                    # berpusat, lalu direbahkan; `n` berarti titik terendah
    turn = Rot(0, 90, 0) if axis == "u" else Rot(90, 0, 0)
    return Pos(u, v, n + d / 2) * (turn * c)


def _fan(s: dict, detail: bool) -> list[tuple[Solid, str]]:
    size, depth, bore, hub = s["size"], s["depth"], s["bore"], s["hub"]
    r = min(6.0, size * 0.06)
    frame = extrude(RectangleRounded(size, size, r) - Circle(bore / 2), depth)
    p = s["pitch"] / 2
    for x in (-p, p):
        for y in (-p, p):
            frame -= Pos(x, y, -1) * Cylinder(s["hole"] / 2, depth + 2, align=CMIN)
    frame = Pos(0, 0, -depth) * frame
    motor = Pos(0, 0, -depth + 1.0) * Cylinder(hub / 2, depth - 3.0, align=CMIN)
    # Tiga jari-jari penyangga motor di sisi belakang rangka.
    strut = Rectangle(bore / 2, max(2.2, size * 0.022))
    arms = None
    for a in (90, 210, 330):
        arm = Rot(0, 0, a) * (Pos(bore / 4, 0) * strut)
        arms = arm if arms is None else arms + arm
    arms = Pos(0, 0, -depth) * extrude(arms, 2.0)
    out = [(frame, "fan"), (motor + arms, "fan")]
    if detail:
        r0, r1, k = hub / 2 - 0.6, bore / 2 - 1.8, s.get("blades", 7)
        span = math.radians(360 / k * 0.80)
        pts = [(r0 * math.cos(a), r0 * math.sin(a)) for a in (0, span * 0.35, span * 0.7)]
        tip = [(r1 * math.cos(a), r1 * math.sin(a)) for a in (span * 1.12, span * 0.75, span * 0.38)]
        blade = extrude(Polygon(*pts, *tip, align=None), 1.4)
        mid = Axis((0, 0, 0), (math.cos(span * 0.6), math.sin(span * 0.6), 0))
        blade = Pos(0, 0, -depth / 2 - 0.7) * blade.rotate(mid, 24)
        keep = Pos(0, 0, -depth + 3) * Cylinder(bore / 2 - 1.2, depth - 4.5, align=CMIN)
        blade = blade & keep
        for i in range(k):
            out.append((Rot(0, 0, 360 / k * i) * blade, "blade"))
    return out


def _build(shape: list[dict], wall_t: float, detail: bool) -> list[tuple[Part, str, bool]]:
    parts: list[tuple[Part, str, bool]] = []
    for s in shape:
        k, col, outer = s["k"], s.get("col", "dark"), bool(s.get("outer"))
        if k == "fan":
            parts += [(p, c, False) for p, c in _fan(s, detail)]
            continue
        u, v, n = s.get("at", [0, 0, 0])
        if s.get("from") == "inner":
            n -= wall_t
        if k == "box":
            w, h, d = s["size"]
            if s.get("loose") and not detail:
                continue
            parts.append((Pos(u, v, n) * Box(w, h, d, align=CMIN), col, outer))
        elif k == "cyl":
            parts.append((_cyl(s.get("axis", "n"), s["d"], s["h"], (u, v, n)), col, outer))
        elif k == "cone":
            parts.append((Pos(u, v, n) * Cone(s["d"] / 2, s["d2"] / 2, s["h"], align=CMIN), col, outer))
        elif k == "ring":
            parts.append((Pos(u, v, n) * extrude(Circle(s["d"] / 2) - Circle(s["d2"] / 2), s["h"]), col, outer))
        elif k == "hex":
            parts.append((Pos(u, v, n) * extrude(RegularPolygon(s["size"] / 2, 6, major_radius=False) - Circle(s["hole"] / 2), s["h"]), col, outer))
        elif k == "tray":
            w, h, d = s["size"]
            t = s["wall"]
            body = Box(w, h, d, align=CMIN) - Pos(0, 0, t) * Box(w - 2 * 3.0, h - 2 * t, d, align=CMIN)
            parts.append((Pos(u, v, n) * body, col, outer))
        elif k == "dots" and detail:
            w, h, d = s["size"]
            nu, nv = s["nu"], s["nv"]
            for i in range(nu):
                for j in range(nv):
                    x = u - w / 2 + w / nu * (i + 0.5)
                    y = v - h / 2 + h / nv * (j + 0.5)
                    parts.append((Pos(x, y, n) * Box(3.5, 2.8, d, align=CMIN), col, outer))
    return parts


@lru_cache(maxsize=256)
def _cached(cid: str, key: str, wall_t: float, detail: bool) -> tuple:
    return tuple(_build(registry.get(cid)["shape"], wall_t, detail))


def component_parts(cid: str, wall_t: float = 2.4, detail: bool = True) -> tuple:
    """Potongan-potongan berwarna dalam kerangka lokal: ((solid, warna, di_luar_dinding), ...)."""
    import json
    return _cached(cid, json.dumps(registry.get(cid)["shape"]), round(wall_t, 2), detail)


def frame(origin, u, n, rot: float = 0.0) -> Location:
    """Lokasi dari kerangka lokal ke dunia. `rot` memutar komponen mengelilingi sumbu n."""
    a = math.radians(rot)
    v = (n[1] * u[2] - n[2] * u[1], n[2] * u[0] - n[0] * u[2], n[0] * u[1] - n[1] * u[0])
    x = tuple(math.cos(a) * u[i] + math.sin(a) * v[i] for i in range(3))
    return Plane(origin=origin, x_dir=x, z_dir=n).location


__all__ = ["PALETTE", "component_parts", "frame", "Location"]
