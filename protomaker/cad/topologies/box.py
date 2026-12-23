"""Topologi "kotak": badan berlubang di depan + tutup belakang + kaki opsional.

Berkas ini adalah KODE DESAIN. Tidak ada ukuran komponen di sini; semua angka
datang dari parameter P (berkas parameter.json). Mengganti komponen berarti
mengganti P, bukan kode ini. Berkas ini juga disalin ke setiap proyek sehingga
bisa diubah bebas untuk satu proyek tanpa memengaruhi yang lain.

Sumbu dunia (mm): X ke kanan dilihat dari depan, Y dari depan ke belakang,
Z ke atas. Muka depan casing berada di Y = 0, dasar casing di Z = 0.

Fungsi wajib: build(P) -> {nama_bagian: Part}
"""

from __future__ import annotations

import math

from build123d import Align, Box, Circle, Cylinder, Part, Plane, Pos, Rectangle, RectangleRounded, RegularPolygon, Rot, Sketch, SlotOverall, extrude

LOW = (Align.CENTER, Align.CENTER, Align.MIN)


# ------------------------------------------------------------------ alat bantu
def prism(face: str, sketch, a: float, b: float, taper: float = 0.0) -> Part:
    """Tebalkan sketsa 2D dari koordinat a ke b pada arah normal muka (front/back: Y, right/left: X, top/bottom: Z)."""
    lo, hi = min(a, b), max(a, b)
    if face in ("front", "back"):
        return Plane.XZ.offset(-hi) * extrude(sketch, hi - lo, taper=taper)
    if face in ("right", "left"):
        return Plane.YZ.offset(lo) * extrude(sketch, hi - lo, taper=taper)
    return Plane.XY.offset(lo) * extrude(sketch, hi - lo, taper=taper)


def rounded(w: float, h: float, r: float) -> Sketch:
    r = min(r, w / 2 - 0.01, h / 2 - 0.01)
    return RectangleRounded(w, h, r) if r > 0.05 else Rectangle(w, h)


def grille(d: float, hub: float, G: dict, fine: bool = False) -> Sketch:
    """Bukaan gril: lingkaran d dikurangi batang. Jarak antarbatang dibatasi supaya jari tidak masuk."""
    bar, gap = G["bar"], G["gap"]
    R = d / 2
    opening = Circle(R)
    if G["style"] == "honeycomb" or fine:
        cell = gap + 0.6 if not fine else 3.2           # lebar datar lubang segi enam
        pitch = cell + (bar * 0.9 if not fine else G["fine"])
        holes = []
        n = int(R / pitch) + 2
        for i in range(-n, n + 1):
            for j in range(-n, n + 1):
                x = pitch * (i + 0.5 * (j % 2))
                y = pitch * math.sqrt(3) / 2 * j
                rr = math.hypot(x, y)
                if rr + cell / math.sqrt(3) <= R and (not hub or rr - cell / math.sqrt(3) >= hub / 2):
                    holes.append(Pos(x, y) * RegularPolygon(cell / math.sqrt(3), 6, rotation=30))
        return Sketch() + holes
    solid = []
    if G["style"] == "bars":
        k = int(d / (bar + gap)) + 1
        for i in range(-k, k + 1):
            solid.append(Pos(0, i * (bar + gap)) * Rectangle(d + 2, bar))
        solid += [Rectangle(bar * 1.3, d + 2)]
    else:
        r = hub / 2
        solid.append(Circle(r))
        k = max(1, math.ceil((R - r) / (gap + 0.5 + bar / 2)) - 1)
        step = (R - r) / (k + 1)
        for i in range(1, k + 1):
            m = r + step * i
            solid.append(Circle(m + bar / 2) - Circle(m - bar / 2))
        for i in range(G["spokes"]):
            solid.append(Rot(0, 0, 360 / G["spokes"] * i + 30) * (Pos((R + 1) / 2, 0) * Rectangle(R + 1, bar * 1.15)))
    if hub and G["style"] == "bars":
        solid.append(Circle(hub / 2 * 0.6))
    return opening - (Sketch() + solid)


def slots(w: float, h: float) -> Sketch:
    """Deretan celah udara 2,2 mm yang aman dicetak tanpa penyangga."""
    n = max(1, int((h + 2.2) / 4.4))
    y0 = -(n - 1) * 4.4 / 2
    return Sketch() + [Pos(0, y0 + 4.4 * i) * SlotOverall(max(w, 5), 2.2) for i in range(n)]


def outline(f: dict, P: dict) -> Sketch:
    s = f["shape"]
    if s == "circle":
        return Circle(f["d"] / 2)
    if s == "rect":
        return rounded(f["w"], f["h"], f.get("r", 0))
    if s == "slots":
        return slots(f["w"], f["h"])
    return grille(f["d"], f.get("hub", 0), P["grille"], f.get("fine", False))


def corner_brackets(f: dict, clear: float) -> list[tuple[Sketch, float]]:
    """Empat penahan sudut untuk papan w x h. Hasil: pasangan (sketsa, tinggi)."""
    th, w, h = 1.6, f["w"] + 2 * clear, f["h"] + 2 * clear
    leg_x, leg_y = min(9.0, w * 0.3), min(9.0, h * 0.34)
    walls, pads = [], []
    for sx in (-1, 1):
        for sy in (-1, 1):
            shut = f.get("open") == ("right" if sx > 0 else "left")
            # sisi panjang selalu ditahan; sisi port dibiarkan terbuka karena berhimpit dengan dinding
            x_in = w / 2 - leg_x if not shut else w / 2 - leg_x
            x_out = w / 2 + (th if not shut else -clear)
            walls.append(Pos(sx * (x_in + x_out) / 2, sy * (h / 2 + th / 2)) * Rectangle(x_out - x_in, th))
            if not shut:
                walls.append(Pos(sx * (w / 2 + th / 2), sy * (h / 2 + th - (leg_y + th) / 2)) * Rectangle(th, leg_y + th))
            pads.append(Pos(sx * (w / 2 - 1.3 - (clear if shut else 0)), sy * (h / 2 - 1.0)) * Rectangle(2.6, 2.0 + 0.02))
    out = [(Sketch() + walls, f["rise"])]
    if f["lift"] > 0.3:
        out.append((Sketch() + pads, f["lift"]))
    return out


# ------------------------------------------------------------------ badan
def body(P: dict) -> Part:
    b = P["box"]
    Wo, Ho, Do, W, H = b["Wo"], b["Ho"], b["Do"], b["W"], b["H"]
    t, tf, tc, r, c = b["t"], b["tf"], b["tc"], b["r"], b["chamfer"]
    mid = Pos(0, Ho / 2)
    outer = mid * rounded(Wo, Ho, r)
    inner = mid * rounded(W, H, max(r - t, 0.8))

    part = prism("front", outer, c, Do) + _bevel(outer, c)
    hd = P["handle"]
    if hd:
        tall = Pos(0, (Ho + hd["h"]) / 2) * rounded(Wo, Ho + hd["h"], r)
        slot = Pos(0, Ho + hd["h"] - 12.0 / 1 - hd["slot_h"] / 2) * rounded(hd["slot_w"], hd["slot_h"], hd["slot_h"] / 2 - 0.05)
        part += prism("front", tall, c, hd["depth"]) + _bevel(tall, c)
        part -= prism("front", slot, -1, hd["depth"] + 1)
    part -= prism("front", inner, tf, Do + 1)

    # tiang sekrup di empat pojok, menyatu dengan dinding
    post, reach = b["post"], Do - tc
    corners = [Pos(sx * (W / 2 - post / 2), Ho / 2 + sz * (H / 2 - post / 2)) * Rectangle(post, post) for sx in (-1, 1) for sz in (-1, 1)]
    part += prism("front", (Sketch() + corners) & inner, tf, reach)

    if P["duct"]:
        d = P["duct"]
        wall = Pos(0, d["z"] + d["t"] / 2) * Rectangle(W, d["t"])
        part += prism("front", wall & inner, tf, reach - 0.4)
        nw, nh = d["notch"]                                   # lubang kabel kipas menembus sekat
        part -= Pos(W / 2 - post - nw / 2 - 1.0, reach - nh / 2, d["z"] - 1) * Box(nw, nh + 1, d["t"] + 2, align=LOW)

    part = _features(part, P, "front", tf, 0.0, +1)
    part = _features(part, P, "right", Wo / 2 - t, Wo / 2, -1)
    part = _features(part, P, "left", -Wo / 2 + t, -Wo / 2, +1)
    part = _features(part, P, "top", Ho - t, Ho, -1)
    part = _features(part, P, "bottom", t, 0.0, +1)

    s = P["screw"]
    for sx in (-1, 1):
        for sz in (-1, 1):
            x, z = screw_at(P, sx, sz)
            part -= Pos(x, reach + 0.01, z) * (Rot(90, 0, 0) * Cylinder(s["pilot"] / 2, s["depth"], align=LOW))
    if P["feet"]:
        for x, y in foot_screws(P):
            part -= Pos(x, y, -1) * Cylinder(P["feet"]["hole"] / 2, t + 2, align=LOW)
    return part


def _bevel(sketch, c: float) -> Part:
    """Tepi depan miring 45 derajat; mencegah kaki gajah di lapisan pertama dan enak dipegang."""
    return Plane.XZ.offset(-c) * extrude(sketch, c, taper=45)


def _features(part: Part, P: dict, face: str, inside: float, outside: float, inward: int) -> Part:
    """Lubang dan penahan pada satu muka. `inward`: arah menuju rongga sepanjang normal muka."""
    clear = P["box"]["clear"]
    for f in P[face]:
        at = Pos(*f["at"])
        if f["op"] == "cut":
            part -= prism(face, at * outline(f, P), inside + inward * 0.6, outside - inward * 3.0)
        elif f["op"] == "holes":
            p = f["pitch"] / 2
            dots = Sketch() + [Pos(sx * p, sy * p) * Circle(f["d"] / 2) for sx in (-1, 1) for sy in (-1, 1)]
            part -= prism(face, at * dots, inside + inward * 0.6, outside - inward * 3.0)
        elif f["op"] == "thin":
            part -= prism(face, at * outline(f, P), inside + inward * 0.6, outside + inward * f["leave"])
        elif f["op"] == "recess":
            part -= prism(face, at * outline(f, P), outside + inward * f["deep"], outside - inward * 3.0)
        elif f["op"] == "corners":
            for sketch, rise in corner_brackets(f, clear):
                part += prism(face, at * sketch, inside - inward * 0.01, inside + inward * rise)
        elif f["op"] == "ring":
            ring = Circle(f["d"] / 2 + 1.6) - Circle(f["d"] / 2)
            part += prism(face, at * ring, inside - inward * 0.01, inside + inward * f["rise"])
        elif f["op"] == "posts":
            spots = [Pos(sx * f["pu"] / 2, sy * f["pv"] / 2) for sx in (-1, 1) for sy in (-1, 1)]
            part += prism(face, at * (Sketch() + [q * Circle(f["d"] / 2) for q in spots]), inside - inward * 0.01, inside + inward * f["rise"])
            depth = inside - inward * (abs(inside - outside) - 0.9)
            part -= prism(face, at * (Sketch() + [q * Circle(f["pilot"] / 2) for q in spots]), depth, inside + inward * (f["rise"] + 1))
    return part


def screw_at(P: dict, sx: int, sz: int) -> tuple[float, float]:
    b = P["box"]
    k = b["post"] / 2 + 0.2
    return sx * (b["W"] / 2 - k), b["Ho"] / 2 + sz * (b["H"] / 2 - k)


def foot_screws(P: dict) -> list[tuple[float, float]]:
    f = P["feet"]
    return [(sx * f["x"], y) for sx in (-1, 1) for y in f["y"]]


# ------------------------------------------------------------------ tutup belakang
def cover(P: dict) -> Part:
    b = P["box"]
    W, H, Ho, Do, tc, c = b["W"], b["H"], b["Ho"], b["Do"], b["tc"], b["clear"]
    y_in = Do - tc
    plate = Pos(0, Ho / 2) * rounded(W - 2 * c, H - 2 * c, max(b["r"] - b["t"] - c, 0.8))
    part = prism("back", plate, y_in, Do)

    for f in P["cover"]:
        at = Pos(*f["at"])
        if f["op"] == "cut":
            part -= prism("back", at * outline(f, P), y_in - 0.6, Do + 1)
        elif f["op"] == "corners":
            for sketch, rise in corner_brackets(f, c):
                part += prism("back", at * sketch, y_in - rise, y_in + 0.01)
        elif f["op"] == "ring":
            part += prism("back", at * (Circle(f["d"] / 2 + 1.6) - Circle(f["d"] / 2)), y_in - f["rise"], y_in + 0.01)
    for v in P["vents"]:
        part -= prism("back", Pos(*v["at"]) * slots(v["w"], v["h"]), y_in - 0.6, Do + 1)
    for k in P["keyholes"]:
        x, z = k["at"]
        key = (Pos(x, z) * Circle(4.2)) + (Pos(x, z + 5.0) * Rectangle(4.4, 10.0)) + (Pos(x, z + 10.0) * Circle(2.2))
        part -= prism("back", key, y_in - 0.6, Do + 1)
    for sx in (-1, 1):
        for sz in (-1, 1):
            x, z = screw_at(P, sx, sz)
            part -= prism("back", Pos(x, z) * Circle(P["screw"]["hole"] / 2), y_in - 0.6, Do + 1)
    return part


# ------------------------------------------------------------------ kaki
def foot(P: dict, side: int) -> Part:
    b, f = P["box"], P["feet"]
    length = b["Do"] + 2 * f["ext"]
    bar = Plane.XY.offset(-f["h"]) * extrude(Pos(0, b["Do"] / 2) * rounded(f["w"], length, f["w"] / 2 - 0.05), f["h"])
    for y in f["y"]:
        bar -= Pos(0, y, -f["h"] - 1) * Cylinder(f["hole"] / 2, f["h"] + 2, align=LOW)
        bar -= Pos(0, y, -f["h"] - 0.01) * Cylinder(f["head_d"] / 2, f["head_h"], align=LOW)
    return Pos(side * f["x"], 0, 0) * bar


# ------------------------------------------------------------------ pintu masuk
def build(P: dict) -> dict[str, Part]:
    parts = {"body": body(P), "cover": cover(P)}
    if P["feet"]:
        parts["foot_left"], parts["foot_right"] = foot(P, -1), foot(P, +1)
    return parts


# Arah cetak: rotasi (derajat, sumbu X lalu Y) supaya bidang terbesar menempel di meja cetak.
PRINT_ROTATION = {"body": (90, 0), "cover": (-90, 0), "foot_left": (180, 0), "foot_right": (180, 0)}
