"""Topologi "kotak laser": enam panel lembaran dengan sambungan jari.

Lima panel dilem, panel belakang dipasang dengan empat baut M3 dan mur yang
terjepit di celah T, jadi alatnya tetap bisa dibuka. Panel digambar 2D lalu
ditebalkan, sehingga gambar potong (DXF) dan model 3D berasal dari sketsa yang
sama.

Sumbu dunia sama dengan topologi lain: X kanan, Y ke belakang, Z ke atas.

Fungsi wajib: build(P) -> {nama_bagian: Part}
"""

from __future__ import annotations

import math

from build123d import Circle, Part, Pos, Rectangle, Sketch

from .box import outline, prism, slots

FACE = {"front": "front", "back": "back", "left": "left", "right": "right", "top": "top", "bottom": "bottom", "divider": "top"}


def fingers(a: float, b: float, target: float) -> tuple[list[tuple[float, float]], list[tuple[float, float]]]:
    """Bagi rentang [a,b] menjadi jumlah jari ganjil. Hasil: (milik pertama, milik kedua); jari ujung milik pertama."""
    n = max(3, round((b - a) / target))
    n += 1 - n % 2
    step = (b - a) / n
    cells = [(a + i * step, a + (i + 1) * step) for i in range(n)]
    return cells[0::2], cells[1::2]


def rect(x0: float, x1: float, y0: float, y1: float) -> Sketch:
    return Pos((x0 + x1) / 2, (y0 + y1) / 2) * Rectangle(abs(x1 - x0), abs(y1 - y0))


def marks(P: dict, face: str) -> list[tuple]:
    """Semua potongan pada satu muka sebagai lingkaran ("c", x, y, r) atau kotak ("r", x0, x1, y0, y1), dengan nama kelompoknya."""
    out = []
    for f in P[face]:
        x, y = f["at"]
        group = f["for"] if f.get("ear") or f.get("slot") else None
        if f["op"] == "cut":
            if f["shape"] in ("circle", "grille"):
                out.append(("c", x, y, f["d"] / 2, group))
            else:
                out.append(("r", x - f["w"] / 2, x + f["w"] / 2, y - f["h"] / 2, y + f["h"] / 2, group))
        elif f["op"] in ("holes", "posts"):
            u, v, r = (f["pitch"], f["pitch"], f["d"] / 2) if f["op"] == "holes" else (f["pu"], f["pv"], f["hole"] / 2)
            out += [("c", x + sx * u / 2, y + sy * v / 2, r, None) for sx in (-1, 1) for sy in (-1, 1)]
    return out


def gap(a: tuple, b: tuple) -> float:
    """Jarak antara dua potongan; negatif berarti bertumpuk."""
    if a[0] == "r" and b[0] == "c":
        a, b = b, a
    if a[0] == "c":
        x, y, r = a[1:4]
        if b[0] == "c":
            return math.hypot(x - b[1], y - b[2]) - r - b[3]
        dx, dy = max(b[1] - x, 0, x - b[2]), max(b[3] - y, 0, y - b[4])
        return math.hypot(dx, dy) - r
    dx, dy = max(a[1] - b[2], b[1] - a[2]), max(a[3] - b[4], b[3] - a[4])
    return max(dx, dy) if dx < 0 or dy < 0 else math.hypot(dx, dy)


def tslots(P: dict) -> dict[str, list[float]]:
    """Ketinggian baut panel belakang di sisi kiri dan kanan. Celahnya menjauhi potongan lain, sekat, dan papan yang menempel di dinding itu."""
    b, bar = P["box"], P["grille"]["fine"]
    H, T, deep = b["Ho"], b["t"], b["Do"] - b["t"]
    out = {}
    for side in ("left", "right"):
        busy = marks(P, side)
        if P["duct"]:
            y0, y1 = _tab(b)
            busy.append(("r", y0, y1, P["duct"]["z"], P["duct"]["z"] + T, None))
        for f in P["cover"]:
            if f.get("open") == side:                          # mur menonjol ke rongga, jadi tidak boleh di balik papan
                busy.append(("r", deep - 12, deep, f["at"][1] - f["h"] / 2 - 1.5, f["at"][1] + f["h"] / 2 + 1.5, None))
        low, high = T + bar + 2.85, H - T - bar - 2.85
        spots: list[float] = []
        for goal in (0.16 * H, 0.84 * H):
            free = [z / 2 for z in range(math.ceil(low * 2), int(high * 2) + 1)
                    if all(gap(("r", deep - 13.6, deep, z / 2 - 2.85, z / 2 + 2.85), q) >= bar for q in busy) and all(abs(z / 2 - s) >= 5.7 + bar for s in spots)]
            spots.append(float(min(free, key=lambda z: abs(z - goal))) if free else round(goal, 1))
        out[side] = spots
    return out


def conflicts(P: dict) -> list[str]:
    """Potongan yang terlalu rapat satu sama lain atau terlalu dekat tepi. Dipakai penata letak untuk membuang ukuran yang tidak bisa dipotong."""
    b, bar = P["box"], P["grille"]["fine"]
    T, h, H, deep = b["t"], b["Wo"] / 2, b["Ho"], b["Do"] - b["t"]
    slot = tslots(P)
    area = {"front": (-h + T, h - T, T, H - T), "top": (-h + T, h - T, T, deep), "bottom": (-h + T, h - T, T, deep), "left": (T, deep, T, H - T), "right": (T, deep, T, H - T), "cover": (-h - b["lip"], h + b["lip"], 0.0, H)}
    bad = []
    if deep - 13.6 < T + bar:
        bad.append("celah T terlalu dalam")
    for face, (x0, x1, y0, y1) in area.items():
        cuts = marks(P, face)
        if face in ("left", "right"):
            cuts += [("r", deep - 13.6, deep, z - 2.85, z + 2.85, "t") for z in slot[face]]
            if P["duct"]:
                cuts.append(("r", *_tab(b), P["duct"]["z"], P["duct"]["z"] + T, None))
        if face == "cover":
            cuts += [("c", s * (h - T / 2), z, 3.0, None) for n, s in (("left", -1), ("right", 1)) for z in slot[n]]
            cuts += [("r", v["at"][0] - v["w"] / 2, v["at"][0] + v["w"] / 2, v["at"][1] - v["h"] / 2, v["at"][1] + v["h"] / 2, None) for v in P["vents"]]
            cuts += [("r", k["at"][0] - 4.2, k["at"][0] + 4.2, k["at"][1] - 4.2, k["at"][1] + 12.2, None) for k in P["keyholes"]]
        for i, c in enumerate(cuts):
            u0, u1, v0, v1 = (c[1] - c[3], c[1] + c[3], c[2] - c[3], c[2] + c[3]) if c[0] == "c" else c[1:5]
            open_back = face in ("left", "right") and deep - u1 < T
            if u0 < x0 + bar - 0.01 or v0 < y0 + bar - 0.01 or v1 > y1 - bar + 0.01 or (u1 > x1 - bar + 0.01 and not open_back):
                bad.append(f"{face}: terlalu dekat tepi")
            for q in cuts[i + 1:]:
                if (c[-1] is None or c[-1] != q[-1]) and gap(c, q) < bar - 0.01:
                    bad.append(f"{face}: dua potongan berjarak {gap(c, q):.1f} mm")
    return bad


def _holes(P: dict, face: str) -> list[Sketch]:
    """Semua lubang tembus pada satu muka. Penahan yang hanya bisa dicetak 3D diganti lubang baut atau perekat."""
    out = []
    for f in P[face]:
        at = Pos(*f["at"])
        if f["op"] == "cut":
            out.append(at * outline(f, P))
            if f.get("ear"):                                  # lubang baut yang terlalu dekat bukaan badan disambung jadi celah
                out.append(at * Pos(-f["ear"] * f["reach"] / 2, 0) * Rectangle(f["reach"], f["d"]))
        elif f["op"] == "holes":
            p = f["pitch"] / 2
            out.append(at * (Sketch() + [Pos(sx * p, sy * p) * Circle(f["d"] / 2) for sx in (-1, 1) for sy in (-1, 1)]))
        elif f["op"] == "posts":
            out.append(at * (Sketch() + [Pos(sx * f["pu"] / 2, sy * f["pv"] / 2) * Circle(f["hole"] / 2) for sx in (-1, 1) for sy in (-1, 1)]))
    return out


def panels(P: dict) -> dict[str, Sketch]:
    """Sketsa tiap panel di bidangnya sendiri: depan/belakang (X,Z), kiri/kanan (Y,Z), atas/bawah/sekat (X,Y)."""
    b = P["box"]
    Wo, Ho, Do, T = b["Wo"], b["Ho"], b["Do"], b["t"]
    F = P["meta"].get("finger", 15.0)
    h, deep = Wo / 2, Do - T                                  # sisi samping berhenti di muka dalam panel belakang
    front_z, side_z = fingers(0, Ho, F)
    front_x, cap_x = fingers(-h, h, F)
    side_y, cap_y = fingers(T, deep, F)

    front = rect(-h, h, 0, Ho)
    front -= [rect(s * (h - T), s * h, a, c) for s in (-1, 1) for a, c in side_z] + [rect(a, c, z, z + T) for z in (0, Ho - T) for a, c in cap_x]

    out: dict[str, Sketch] = {"front": front}
    slot = tslots(P)
    for name in ("left", "right"):
        p = rect(0, deep, 0, Ho)
        cuts = [rect(0, T, a, c) for a, c in front_z] + [rect(a, c, z, z + T) for z in (0, Ho - T) for a, c in cap_y]
        for z in slot[name]:                                  # celah T untuk baut M3 x 16 dan mur
            cuts += [rect(deep - 13.6, deep + 1, z - 1.6, z + 1.6), rect(deep - 10.6, deep - 8.0, z - 2.85, z + 2.85)]
        if P["duct"]:
            y0, y1 = _tab(b)
            cuts.append(rect(y0, y1, P["duct"]["z"], P["duct"]["z"] + T))
        for f in P[name]:                                     # port yang terlalu dekat tepi belakang dijadikan takik, bukan strip tipis yang mudah patah
            if f.get("port") and deep - f["at"][0] - f["w"] / 2 < T:
                cuts.append(rect(f["at"][0], deep + 1, f["at"][1] - f["h"] / 2, f["at"][1] + f["h"] / 2))
        out[name] = p - (cuts + _holes(P, name))
    for name in ("top", "bottom"):
        p = rect(-h, h, 0, deep)
        cuts = [rect(a, c, 0, T) for a, c in front_x] + [rect(s * (h - T), s * h, a, c) for s in (-1, 1) for a, c in side_y]
        out[name] = p - (cuts + _holes(P, name))
    front_holes = _holes(P, "front")
    if front_holes:
        out["front"] = out["front"] - front_holes

    back = rect(-h - b["lip"], h + b["lip"], 0, Ho)
    cuts = _holes(P, "cover") + [Pos(*v["at"]) * slots(v["w"], v["h"]) for v in P["vents"]]
    for name, s in (("left", -1), ("right", 1)):
        cuts += [Pos(s * (h - T / 2), z) * Circle(1.6) for z in slot[name]]
    for k in P["keyholes"]:
        x, z = k["at"]
        cuts.append((Pos(x, z) * Circle(4.2)) + (Pos(x, z + 5.0) * Rectangle(4.4, 10.0)) + (Pos(x, z + 10.0) * Circle(2.2)))
    out["back"] = back - cuts

    if P["duct"]:
        y0, y1 = _tab(b)
        w = b["W"] / 2
        plate = rect(-w, w, T, deep - 0.4) + rect(-h, h, y0, y1)
        nw, nh = P["duct"]["notch"]
        out["divider"] = plate - rect(w - nw - 6, w - 6, deep - 0.4 - nh, deep + 1)
    return out


def _tab(b: dict) -> tuple[float, float]:
    mid, half = b["Do"] * 0.36, min(9.0, b["D"] * 0.18)
    return mid - half, mid + half


def spans(P: dict) -> dict[str, tuple[float, float]]:
    """Letak tiap panel pada arah tebalnya."""
    b = P["box"]
    T, h = b["t"], b["Wo"] / 2
    out = {"front": (0, T), "back": (b["Do"] - T, b["Do"]), "left": (-h, -h + T), "right": (h - T, h), "top": (b["Ho"] - T, b["Ho"]), "bottom": (0, T)}
    if P["duct"]:
        out["divider"] = (P["duct"]["z"], P["duct"]["z"] + T)
    return out


def build(P: dict) -> dict[str, Part]:
    where = spans(P)
    return {name: prism(FACE[name], sk, *where[name]) for name, sk in panels(P).items()}


PRINT_ROTATION: dict[str, tuple] = {}
