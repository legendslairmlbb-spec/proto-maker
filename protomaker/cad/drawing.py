"""Gambar teknik dari model yang sudah lolos verifikasi: rakitan, lalu tiap bagian dengan ukuran dan tabel lubang."""

from __future__ import annotations

import math
from typing import Any

import numpy as np
from build123d import Compound, GeomType, Keep, Plane, Pos

from ..registry import SOURCE_LABEL, measures, registry, size_text
from .assembly import LABELS, Placed
from .mesh import Piece
from .render import camera
from .sheet import Sheet, text_width
from .verify import num

A3 = (420.0, 297.0)
SCALES = (5.0, 2.0, 1.0, 1 / 1.5, 1 / 2, 1 / 2.5, 1 / 3, 1 / 5)
VIEW = {"front": ((0, -1, 0), (0, 0, 1)), "back": ((0, 1, 0), (0, 0, 1)), "right": ((1, 0, 0), (0, 0, 1)), "left": ((-1, 0, 0), (0, 0, 1)), "top": ((0, 0, 1), (0, 1, 0)), "bottom": ((0, 0, -1), (0, 1, 0))}


def scale_text(k: float) -> str:
    return f"{num(k)} : 1" if k >= 1 else f"1 : {num(1 / k)}"


class View:
    """Satu tampak: garis hasil penghilangan garis tersembunyi, dalam koordinat dunia yang diproyeksikan."""

    def __init__(self, shape, direction: tuple[float, float, float], up=(0, 0, 1), hidden: bool = False) -> None:
        d = 4000.0
        v = shape.drawing_view(tuple(c * d for c in direction), up, (0, 0, 0))
        self.items = [("outline", e) for e in v.visible] + ([("hidden", e) for e in v.hidden] if hidden else [])
        xs, ys = [], []
        for _, e in self.items:
            b = e.bounding_box()
            xs += [b.min.X, b.max.X]
            ys += [b.min.Y, b.max.Y]
        self.x0, self.x1, self.y0, self.y1 = min(xs), max(xs), min(ys), max(ys)

    @property
    def w(self) -> float:
        return self.x1 - self.x0

    @property
    def h(self) -> float:
        return self.y1 - self.y0

    def draw(self, s: Sheet, ox: float, oy: float, k: float, style: str | None = None) -> None:
        """Titik (x0,y0) tampak diletakkan di (ox,oy) lembar."""
        tx, ty = ox - self.x0 * k, oy - self.y0 * k
        for st, e in self.items:
            st = style or st
            if e.geom_type == GeomType.LINE:
                a, b = e @ 0, e @ 1
                s.line(a.X * k + tx, a.Y * k + ty, b.X * k + tx, b.Y * k + ty, st)
            elif e.geom_type == GeomType.CIRCLE:
                c, r = e.arc_center, e.radius
                a, b, m = e @ 0, e @ 1, e @ 0.5
                if (a - b).length < 1e-4:
                    s.circle(c.X * k + tx, c.Y * k + ty, r * k, st)
                else:
                    t0, t1, tm = (math.degrees(math.atan2(p.Y - c.Y, p.X - c.X)) for p in (a, b, m))
                    if (tm - t0) % 360 > (t1 - t0) % 360:
                        t0, t1 = t1, t0
                    s.arc(c.X * k + tx, c.Y * k + ty, r * k, t0 % 360, t0 % 360 + (t1 - t0) % 360, st)
            else:
                n = 24
                s.poly([((e @ (i / n)).X * k + tx, (e @ (i / n)).Y * k + ty) for i in range(n + 1)], st)


# ------------------------------------------------------------------ bingkai dan kepala gambar
def new_sheet(title: str, meta: dict[str, str], k: float | None, no: int, total: int) -> Sheet:
    w, h = A3
    s = Sheet(w, h, title)
    s.rect(10, 10, w - 20, h - 20, "frame")
    bw, bh = 176, 36
    x, y = w - 10 - bw, 10
    s.rect(x, y, bw, bh, "frame")
    s.line(x + 98, y, x + 98, y + bh, "grid"), s.line(x, y + 12, x + bw, y + 12, "grid"), s.line(x + 98, y + 24, x + bw, y + 24, "grid"), s.line(x + 140, y, x + 140, y + bh, "grid")
    big = next((q for q in (4.0, 3.6, 3.2, 2.8) if text_width(meta["project"], q, True) <= 91), 2.8)
    s.text(x + 3, y + 28.5, fit(meta["project"], 91, big, True), big, bold=True)
    s.text(x + 3, y + 21.5, fit(title, 92, 3.2), 3.2)
    s.text(x + 3, y + 15, f"Bahan: {meta['material']}", 2.3, color="#5b6167")
    s.text(x + 3, y + 7, meta["tolerance"], 2.1, color="#5b6167"), s.text(x + 3, y + 3, "Semua ukuran dalam mm. Dibuat otomatis oleh Proto Maker.", 2.1, color="#5b6167")
    cells = ((98, 24, "Skala", scale_text(k) if k else "Tanpa skala"), (140, 24, "Lembar", f"{no} / {total}"), (98, 12, "Tanggal", meta["date"]), (140, 12, "Versi", meta["version"]), (98, 0, "Proyeksi", "Sudut ketiga"))
    for cx, cy, label, value in cells:
        s.text(x + cx + 2, y + cy + 8, label, 1.9, color="#5b6167"), s.text(x + cx + 2, y + cy + 2.8, value, 2.8)
    # lambang proyeksi sudut ketiga (Amerika): lingkaran di kiri, kerucut di kanan
    px, py = x + 151, y + 6
    s.circle(px, py, 3.2, "thin"), s.circle(px, py, 1.6, "thin")
    s.poly([(px + 7, py - 1.6), (px + 7, py + 1.6), (px + 16, py + 3.2), (px + 16, py - 3.2)], "thin", True)
    s.line(px - 4.5, py, px + 18, py, "center"), s.line(px, py - 4.5, px, py + 4.5, "center")
    return s


def fit(s: str, width: float, size: float, bold: bool = False) -> str:
    if text_width(s, size, bold) <= width:
        return s
    while s and text_width(s + "…", size, bold) > width:
        s = s[:-1]
    return s.rstrip() + "…"


def table(s: Sheet, x: float, y: float, cols: list[tuple[str, float, str]], rows: list[list[str]], size: float = 2.3) -> float:
    """Tabel dengan sudut kiri atas (x,y). Hasil: koordinat y bagian bawah."""
    rh = size * 1.38 + 2.2
    total = sum(c[1] for c in cols)
    s.line(x, y, x + total, y, "outline")
    for r, row in enumerate([[c[0] for c in cols]] + rows):
        yy = y - rh * (r + 1)
        cx = x
        for (label, width, align), cell in zip(cols, row):
            txt = fit(str(cell), width - 2.4, size)
            s.text(cx + (1.2 if align == "left" else width - 1.2), yy + 1.9, txt, size, "left" if align == "left" else "right", bold=r == 0)
            cx += width
        s.line(x, yy, x + total, yy, "outline" if r in (0, len(rows)) else "thin")
    return y - rh * (len(rows) + 1)


def balloon(s: Sheet, x: float, y: float, tag: str, r: float = 3.1) -> None:
    s.badges.append((x, y, r, tag))


# ------------------------------------------------------------------ tabel lubang
def describe(f: dict[str, Any], P: dict[str, Any]) -> tuple[str, float, float]:
    """Kalimat ukuran fitur, serta setengah lebar dan setengah tingginya."""
    op, sh = f["op"], f.get("shape")
    if op == "cut" and sh == "circle":
        return f"Ø{num(f['d'])}", f["d"] / 2, f["d"] / 2
    if op == "cut" and sh == "rect":
        return f"{num(f['w'])} × {num(f['h'])}" + (f", R{num(f['r'])}" if f.get("r", 0) >= 0.5 else ""), f["w"] / 2, f["h"] / 2
    if op == "cut" and sh == "slots":
        return f"Celah udara {num(f['w'])} × {num(f['h'])}", f["w"] / 2, f["h"] / 2
    if op == "cut":
        return f"Gril Ø{num(f['d'])}", f["d"] / 2 * 0.72, f["d"] / 2 * 0.72
    if op == "holes":
        return f"4 × Ø{num(f['d'])}, jarak {num(f['pitch'])}", f["pitch"] / 2, f["pitch"] / 2
    if op == "thin":
        return f"Jendela cahaya {num(f['w'])} × {num(f['h'])}, sisa {num(f['leave'])}", f["w"] / 2, f["h"] / 2
    if op == "recess":
        return f"Cekungan {num(f['w'])} × {num(f['h'])}, dalam {num(f['deep'])}", f["w"] / 2, f["h"] / 2
    if op == "corners":
        return f"Penahan {num(f['w'])} × {num(f['h'])}, tinggi {num(f['rise'])}", f["w"] / 2, f["h"] / 2
    if op == "ring":
        return f"Cincin Ø{num(f['d'])}, tinggi {num(f['rise'])}", f["d"] / 2, f["d"] / 2
    if op == "posts" and P["meta"]["method"] == "laser_cut":
        return f"4 × Ø{num(f['hole'])}, jarak {num(f['pu'])} × {num(f['pv'])}", f["pu"] / 2, f["pv"] / 2
    if op == "posts":
        return f"4 tiang Ø{num(f['d'])}, jarak {num(f['pu'])} × {num(f['pv'])}", f["pu"] / 2, f["pv"] / 2
    return op, 3.0, 3.0


def features(P: dict[str, Any], face: str, letter: str, names: dict[str, str]) -> list[dict[str, Any]]:
    """Daftar fitur bernomor pada satu muka, siap untuk tabel dan penanda."""
    out: list[dict[str, Any]] = []
    ties: dict[str, list[dict]] = {}
    laser = P["meta"]["method"] == "laser_cut"
    for f in P[face]:
        if f.get("tie"):
            ties.setdefault(f["for"], []).append(f)
            continue
        if laser and f["op"] in ("corners", "ring", "thin", "recess"):
            continue
        text, hw, hh = describe(f, P)
        row = {"at": f["at"], "text": text, "hw": hw, "hh": hh, "for": names.get(f.get("for", ""), "")}
        if f["op"] == "holes":                                # penanda menunjuk salah satu lubang, bukan titik tengah pola
            row.update(point=[f["at"][0] - f["pitch"] / 2, f["at"][1] + f["pitch"] / 2], hw=f["d"] / 2, hh=f["d"] / 2)
        out.append(row)
    for ref, group in ties.items():
        cx, cy = (sum(g["at"][i] for g in group) / len(group) for i in (0, 1))
        out.append({"at": [cx, cy], "text": f"{len(group)} celah cable tie {num(group[0]['w'])} × {num(group[0]['h'])}", "hw": max(abs(g["at"][0] - cx) for g in group), "hh": max(abs(g["at"][1] - cy) for g in group), "for": names.get(ref, "")})
    if face == "cover":
        for v in P["vents"]:
            out.append({"at": v["at"], "text": f"Ventilasi {num(v['w'])} × {num(v['h'])}", "hw": v["w"] / 2, "hh": v["h"] / 2, "for": names.get(v["for"], "")})
        for q in P["keyholes"]:
            out.append({"at": q["at"], "text": "Lubang kunci Ø8,4 / 4,4", "hw": 4.2, "hh": 6, "for": "Gantung ke dinding"})
    for i, f in enumerate(out):
        f["tag"] = f"{letter}{i + 1}"
    return out


def mark(s: Sheet, v: View, ox: float, oy: float, k: float, feats: list[dict[str, Any]], flip: bool = False) -> None:
    """Penanda bulat di dekat tiap fitur, disebar supaya tidak saling menutupi."""
    used: list[tuple[float, float]] = []
    for f in feats:
        if not f["tag"]:
            continue
        spot = f.get("point", f["at"])
        x, y = (-spot[0] if flip else spot[0]), spot[1]
        cx, cy = ox + (x - v.x0) * k, oy + (y - v.y0) * k
        best = None
        for ring in (4.6, 8.5, 13.0, 18.0):
            for a in (45, 135, 315, 225, 90, 0, 180, 270):
                c, q = math.cos(math.radians(a)), math.sin(math.radians(a))
                px, py = cx + c * (f["hw"] * k * (0.72 if a % 90 else 1) + ring), cy + q * (f["hh"] * k * (0.72 if a % 90 else 1) + ring)
                near = min((math.hypot(px - ux, py - uy) for ux, uy in used), default=99)
                if near > 7.2 and (best is None or best[0] < 7.2):
                    best = (near, px, py, c, q)
            if best:
                break
        if not best:
            continue
        _, px, py, c, q = best
        used.append((px, py))
        s.line(px, py, cx + c * f["hw"] * k * (0.72 if abs(c * q) > 0.1 else 1), cy + q * f["hh"] * k * (0.72 if abs(c * q) > 0.1 else 1), "leader")
        balloon(s, px, py, f["tag"])


def hatch(s: Sheet, faces, ox: float, oy: float, k: float, x0: float, y0: float, step: float = 2.4) -> None:
    """Arsir 45 derajat pada muka potongan (bidang YZ)."""
    segs: list[tuple[float, float, float, float]] = []
    for f in faces:
        for w in [f.outer_wire(), *f.inner_wires()]:
            for e in w.edges():
                n = 1 if e.geom_type == GeomType.LINE else 12
                pts = [e @ (i / n) for i in range(n + 1)]
                for a, b in zip(pts, pts[1:]):
                    segs.append((ox + (a.Y - x0) * k, oy + (a.Z - y0) * k, ox + (b.Y - x0) * k, oy + (b.Z - y0) * k))
    if not segs:
        return
    r2 = math.sqrt(0.5)
    U = [((ax + ay) * r2, (ay - ax) * r2, (bx + by) * r2, (by - bx) * r2) for ax, ay, bx, by in segs]      # u searah arsir, v tegak lurus
    lo, hi = min(min(q[1], q[3]) for q in U), max(max(q[1], q[3]) for q in U)
    v = lo + step / 2
    while v < hi:
        hits = sorted(q[0] + (v - q[1]) * (q[2] - q[0]) / (q[3] - q[1]) for q in U if (q[1] > v) != (q[3] > v))
        for a, b in zip(hits[0::2], hits[1::2]):
            s.line((a - v) * r2, (a + v) * r2, (b - v) * r2, (b + v) * r2, "thin")
        v += step


def section_faces(half, x: float):
    return [f for f in half.faces() if f.geom_type == GeomType.PLANE and abs(f.center().X - x) < 1e-3 and abs(abs(f.normal_at(f.center()).X) - 1) < 1e-6]


def pick_scale(w: float, h: float, room_w: float, room_h: float, fixed_w: float = 0.0, fixed_h: float = 0.0) -> float:
    for k in SCALES:
        if w * k + fixed_w <= room_w and h * k + fixed_h <= room_h:
            return k
    return SCALES[-1]


ORIGIN = {"X": "X dari tengah", "Y": "Y dari depan", "Z": "Z dari dasar"}
AXES = {"front": "XZ", "cover": "XZ", "right": "YZ", "left": "YZ", "top": "XY", "bottom": "XY"}


def feature_rows(feats: list[dict[str, Any]]) -> list[list[str]]:
    return [[f["tag"], num(f["at"][0]), num(f["at"][1]), f["text"], f["for"]] for f in feats]


def feature_table(s: Sheet, x: float, y: float, title: str, face: str, feats: list[dict[str, Any]]) -> float:
    if not feats:
        return y
    s.text(x, y + 1.6, title, 2.8, bold=True)
    a, b = AXES[face]
    s.text(x, y - 2.6, f"{ORIGIN[a]}, {ORIGIN[b]}", 2.0, color="#5b6167")
    cols = [("No", 9, "left"), (a, 15, "right"), (b, 15, "right"), ("Bentuk dan ukuran", 52, "left"), ("Untuk", 31, "left")]
    return table(s, x, y - 4.4, cols, feature_rows(feats)) - 9


# ------------------------------------------------------------------ lembar-lembar
FIT_LABEL = {"ok": "Sama", "diff": "BEDA", "todo": "Belum pasti"}


def fit_table(s: Sheet, y: float, placed: list[Placed], first: int, fits: dict[str, Any], date: str) -> None:
    """Ukuran tiap komponen yang dipakai gambar ini, sumbernya, dan apakah barang di toko sudah dipastikan sama."""
    numbers: dict[str, list[str]] = {}
    for i, c in enumerate(q for q in placed if not q.external and q.solids):
        numbers.setdefault(c.cid, []).append(str(first + i))
    rows, states = [], set()
    for cid, tags in numbers.items():
        c = registry.get(cid)
        if not measures(c):
            continue
        state = "Diukur" if c["dims_source"] == "measured" else FIT_LABEL.get((fits.get(cid) or {}).get("state", "todo"), "Belum pasti")
        states.add(state)
        rows.append([", ".join(tags), c["short"], size_text(c), SOURCE_LABEL[c["dims_source"]].split(",")[0], state])
    if not rows:
        return
    s.text(272, y, "Ukuran komponen dan kecocokan dengan barang", 3.2, bold=True)
    y = table(s, 272, y - 4, [("No", 11.5, "left"), ("Komponen", 36, "left"), ("Ukuran (mm)", 29, "left"), ("Sumber ukuran", 37, "left"), ("Barang", 19.5, "left")], rows)
    notes = [f"Kecocokan dengan barang di toko per {date}."]
    if "Belum pasti" in states:
        notes.append("Ukur dulu barang bertanda Belum pasti sebelum membuat casing.")
    if "BEDA" in states:
        notes.append("Barang bertanda BEDA tidak akan pas dengan casing ini.")
    for i, n in enumerate(notes):
        s.text(272, y - 5 - i * 4.2, n, 2.3, color="#5b6167")


def assembly_sheet(pieces: list[Piece], parts: dict[str, Any], placed: list[Placed], P: dict[str, Any], meta: dict[str, str], no: int, total: int, fits: dict[str, Any] | None = None) -> Sheet:
    by = {p.name: p for p in pieces}
    right, up, toward = camera(-52, 22)
    shapes, centers = [], []
    seen_mat = P["meta"]["material"]
    for name, part in parts.items():
        ex = by[name].explode
        shapes.append(Pos(*ex) * part)
        c = part.bounding_box().center()
        centers.append(((c.X + ex[0], c.Y + ex[1], c.Z + ex[2]), LABELS.get(name, name), "1", f"{'Cetak 3D' if P['meta']['method'] == '3d_print' else 'Potong laser'}, {seen_mat}"))
    for c in placed:
        if c.external or not c.solids:
            continue
        ex = by[c.ref].explode
        shapes += [Pos(*ex) * q for q in c.solids]
        lo, hi = by[c.ref].bounds()
        mid = (lo + hi) / 2
        centers.append(((mid[0] + ex[0], mid[1] + ex[1], mid[2] + ex[2]), c.label, "1", registry.get(c.cid)["name"]))
    v = View(Compound([q for sh in shapes for q in sh.solids()]), tuple(toward))
    room_w, room_h = 232.0, 252.0
    k = min(room_w / v.w, room_h / v.h, 1.6)
    s = new_sheet("Rakitan terurai", meta, None, no, total)
    ox, oy = 22 + (room_w - v.w * k) / 2, 22 + (room_h - v.h * k) / 2
    v.draw(s, ox, oy, k)
    # balon ditaruh di ruang kosong terdekat, dihitung dari kotak proyeksi tiap benda
    M = np.array([right, up])
    boxes = []
    for name in [*parts, *[c.ref for c in placed if not c.external and c.solids]]:
        pc = by[name]
        pts = np.concatenate([m.v for m in pc.meshes]) + np.array(pc.explode)
        q = pts @ M.T
        boxes.append((ox + (q[:, 0].min() - v.x0) * k, oy + (q[:, 1].min() - v.y0) * k, ox + (q[:, 0].max() - v.x0) * k, oy + (q[:, 1].max() - v.y0) * k))
    used: list[tuple[float, float]] = []
    for i in sorted(range(len(centers)), key=lambda j: (boxes[j][2] - boxes[j][0]) * (boxes[j][3] - boxes[j][1])):
        c = np.array(centers[i][0])
        sx, sy = ox + (float(c @ right) - v.x0) * k, oy + (float(c @ up) - v.y0) * k
        best = None
        for dist in (9, 14, 20, 28, 38, 50, 64, 80):
            for ang in range(0, 360, 15):
                ca, sa = math.cos(math.radians(ang)), math.sin(math.radians(ang))
                bx0, by0, bx1, by1 = boxes[i]
                x, y = min(max(sx + ca * ((bx1 - bx0) / 2 + dist), 16), 258), min(max(sy + sa * ((by1 - by0) / 2 + dist), 16), 281)
                clash = sum(b[0] - 4 < x < b[2] + 4 and b[1] - 4 < y < b[3] + 4 for b in boxes) * 40 + sum(math.hypot(x - ux, y - uy) < 8 for ux, uy in used) * 90
                along = [(sx + (x - sx) * t, sy + (y - sy) * t) for t in (0.25, 0.5, 0.75)]
                clash += sum(b[0] < ax < b[2] and b[1] < ay < b[3] for j, b in enumerate(boxes) if j != i for ax, ay in along) * 9
                cost = clash + math.hypot(x - sx, y - sy) * 0.35
                if best is None or cost < best[0]:
                    best = (cost, x, y)
        _, x, y = best
        used.append((x, y))
        s.line(x, y, sx, sy, "leader")
        s.solids.append(([(sx + 0.55 * math.cos(a), sy + 0.55 * math.sin(a)) for a in (0, 1.05, 2.1, 3.14, 4.2, 5.2)], "#15181b"))
        balloon(s, x, y, str(i + 1))
    s.text(272, 278, "Daftar bagian", 3.2, bold=True)
    y = table(s, 272, 274, [("No", 9, "left"), ("Bagian", 36, "left"), ("Jml", 9, "right"), ("Bahan atau komponen", 79, "left")], [[str(i + 1), n, q, d] for i, (_, n, q, d) in enumerate(centers)])
    fit_table(s, y - 11, placed, len(parts) + 1, fits or {}, meta["date"])
    return s


def body_sheet(part, P: dict[str, Any], names: dict[str, str], meta: dict[str, str], no: int, total: int) -> Sheet:
    b = P["box"]
    fan = next((f for f in P["front"] if f["op"] == "holes"), None)
    cut_x = float(fan["at"][0]) if fan else next((float(f["at"][0]) for f in P["front"]), 0.0)
    front, side = View(part, *VIEW["front"]), View(part, *VIEW["right"])
    half = part.split(Plane.YZ.offset(cut_x), keep=Keep.BOTTOM)
    sec = View(half, *VIEW["right"])
    room = 420 - 20 - 128 - 8
    k = pick_scale(front.w + side.w + sec.w, max(front.h, side.h), room, 297 - 20, 84, 40)
    s = new_sheet("Badan casing", meta, k, no, total)
    h = front.h * k
    oy = max(20 + 12.0, 10 + (277 - h) / 2)
    x1 = 34.0
    front.draw(s, x1, oy, k)
    x2 = x1 + front.w * k + 24
    side.draw(s, x2, oy, k)
    x3 = x2 + side.w * k + 26
    sec.draw(s, x3, oy, k)
    hatch(s, section_faces(half, cut_x), x3, oy, k, sec.x0, sec.y0)
    F = features(P, "front", "A", names)
    R, L = features(P, "right", "B", names), features(P, "left", "C", names)
    T, B = features(P, "top", "D", names), features(P, "bottom", "E", names)
    cx = x1 + (0 - front.x0) * k
    s.line(cx, oy - 4, cx, oy + h + 4, "center")
    if fan:
        fy = oy + (fan["at"][1] - front.y0) * k
        s.line(x1 - 4, fy, x1 + front.w * k + 4, fy, "center")
    mark(s, front, x1, oy, k, F), mark(s, side, x2, oy, k, R)
    # ukuran luar
    s.dim(x1, oy, x1 + front.w * k, oy, oy - 13, num(front.w), "h")
    s.dim(x1, oy, x1, oy + h, x1 - 12, num(front.h), "v")
    s.dim(x2, oy, x2 + side.w * k, oy, oy - 13, num(side.w), "h")
    if P["handle"]:
        s.dim(x2 + side.w * k, oy, x2 + side.w * k, oy + b["Ho"] * k, x2 + side.w * k + 9, num(b["Ho"]), "v")
    s.dim(x3, oy + h * 0.5, x3 + b["tf"] * k, oy + h * 0.5, oy - 13, num(b["tf"]), "h")
    s.leader(x1 + b["r"] * 0.3 * k, oy + b["r"] * 0.3 * k, x1 + 10, oy - 5.2, f"R{num(b['r'])}")
    for x, w, label in ((x1, front.w * k, "Tampak depan"), (x2, side.w * k, "Tampak kanan"), (x3, sec.w * k, "Potongan A-A")):
        s.text(x + w / 2, oy + h + 9.5, label, 2.8, "center", bold=True)
    ax = x1 + (cut_x - front.x0) * k
    for y, d in ((oy - 3, -1), (oy + h + 3, 1)):
        s.line(ax, y, ax, y + d * 1.5, "outline"), s.text(ax + 1.2, y + d * 1.5 - (2.2 if d < 0 else 0), "A", 2.4, bold=True)
    y = 278.0
    y = feature_table(s, 282, y, "Muka depan", "front", F + _screws(P, "A", len(F), body=True))
    for title, face, rows in (("Sisi kanan", "right", R), ("Sisi kiri", "left", L), ("Sisi atas", "top", T), ("Sisi bawah", "bottom", B)):
        y = feature_table(s, 282, y, title, face, rows)
    s.text(282, max(y - 1, 50), f"Tebal dinding {num(b['t'])}, muka depan {num(b['tf'])}, tepi depan dipinggul {num(b['chamfer'])} × 45°.", 2.2, color="#5b6167")
    return s


def _screws(P: dict[str, Any], letter: str, start: int, body: bool) -> list[dict[str, Any]]:
    if not P["box"]["post"]:
        return []
    from .topologies.box import screw_at
    x, z = screw_at(P, 1, 1)
    sc = P["screw"]
    text = f"4 × Ø{num(sc['pilot'])} dalam {num(sc['depth'])}, dari belakang" if body else f"4 × Ø{num(sc['hole'])}, di pojok"
    return [{"tag": "" if body else f"{letter}{start + 1}", "at": [x, z], "text": text, "hw": 1.5, "hh": 1.5, "for": "Sekrup M3 × 10"}]


def cover_sheet(part, P: dict[str, Any], names: dict[str, str], meta: dict[str, str], no: int, total: int) -> Sheet:
    inside, side = View(part, *VIEW["front"]), View(part, *VIEW["right"])
    room = 420 - 20 - 128 - 8
    k = pick_scale(inside.w + side.w, max(inside.h, side.h), room, 277, 66, 40)
    s = new_sheet("Tutup belakang, dilihat dari dalam", meta, k, no, total)
    h = inside.h * k
    oy = max(32.0, 10 + (277 - h) / 2)
    x1 = 34.0
    inside.draw(s, x1, oy, k)
    x2 = x1 + inside.w * k + 24
    side.draw(s, x2, oy, k)
    F = features(P, "cover", "F", names)
    F += _screws(P, "F", len(F), body=False)
    mark(s, inside, x1, oy, k, F)
    cx = x1 + (0 - inside.x0) * k
    s.line(cx, oy - 4, cx, oy + h + 4, "center")
    s.dim(x1, oy, x1 + inside.w * k, oy, oy - 10, num(inside.w), "h")
    s.dim(x1, oy, x1, oy + h, x1 - 12, num(inside.h), "v")
    s.dim(x2, oy, x2 + side.w * k, oy, oy - 13, num(side.w), "h")
    for x, w, label in ((x1, inside.w * k, "Dari dalam"), (x2, side.w * k, "Dari samping")):
        s.text(x + w / 2, oy + h + 7, label, 2.8, "center", bold=True)
    feature_table(s, 282, 278, "Lubang dan penahan", "cover", F)
    return s


def simple_sheet(title: str, items: list[tuple[str, Any, tuple]], meta: dict[str, str], no: int, total: int, note: str = "") -> Sheet:
    """Beberapa tampak sederhana berjajar dengan ukuran luar saja (kaki, panel kecil)."""
    views = [(label, View(shape, *d)) for label, shape, d in items]
    k = pick_scale(sum(v.w for _, v in views), max(v.h for _, v in views), 380, 220, 40 * len(views) + 10, 40)
    s = new_sheet(title, meta, k, no, total)
    x, top = 40.0, 150 + max(v.h for _, v in views) * k / 2
    for label, v in views:
        oy = top - v.h * k
        v.draw(s, x, oy, k)
        s.dim(x, oy, x + v.w * k, oy, oy - 9, num(v.w), "h"), s.dim(x, oy, x, oy + v.h * k, x - 9, num(v.h), "v")
        s.text(x + v.w * k / 2, top + 7, label, 2.8, "center", bold=True)
        x += v.w * k + 40
    if note:
        s.text(20, 20, note, 2.4, color="#5b6167")
    return s


PANEL_VIEW = {"front": "front", "back": "front", "left": "right", "right": "right", "top": "top", "bottom": "top", "divider": "top"}


def panel_sheets(parts: dict[str, Any], P: dict[str, Any], names: dict[str, str], meta: dict[str, str], start: int, total: int) -> list[Sheet]:
    """Panel laser: dua lembar tampak ukuran luar dan tabel lubang per muka."""
    out = []
    groups = (("front", "back"), ("left", "right"), ("top", "bottom", "divider"))
    titles = ("Panel depan dan belakang", "Panel samping", "Panel atas, bawah, dan sekat")
    for i, (group, title) in enumerate(zip(groups, titles)):
        have = [g for g in group if g in parts]
        views = [(g, View(parts[g], *VIEW[PANEL_VIEW[g]])) for g in have]
        stack = i == 2
        k = pick_scale(max(v.w for _, v in views) if stack else sum(v.w for _, v in views), sum(v.h for _, v in views) if stack else max(v.h for _, v in views), 262, 277, 34 if stack else 34 * len(views) + 10, 34 * len(views) if stack else 40)
        s = new_sheet(title, meta, k, start + i, total)
        x, y = 34.0, 262.0
        ty = 278.0
        for g, v in views:
            oy = y - v.h * k
            v.draw(s, x, oy, k)
            face = {"back": "cover"}.get(g, g)
            letter = {"front": "A", "cover": "F", "right": "B", "left": "C", "top": "D", "bottom": "E"}.get(face)
            feats = features(P, face, letter, names) if letter else []
            if g == "back":
                from .topologies.box_laser import tslots
                z = tslots(P)["right"][1]
                feats.append({"tag": f"F{len(feats) + 1}", "at": [P["box"]["Wo"] / 2 - P["box"]["t"] / 2, z], "text": "4 × Ø3,2 di sisi kiri dan kanan", "hw": 1.6, "hh": 1.6, "for": "Baut M3 × 16"})
            mark(s, v, x, oy, k, feats)
            s.dim(x, oy, x + v.w * k, oy, oy - 8, num(v.w), "h"), s.dim(x, oy, x, oy + v.h * k, x - 9, num(v.h), "v")
            s.text(x + v.w * k / 2, oy + v.h * k + 5, LABELS[g], 2.8, "center", bold=True)
            ty = feature_table(s, 282, ty, LABELS[g], face if letter else "top", feats)
            if stack:
                y = oy - 26
            else:
                x += v.w * k + 32
        out.append(s)
    return out


def drawings(spec, P: dict[str, Any], parts: dict[str, Any], placed: list[Placed], pieces: list[Piece], meta: dict[str, str], fits: dict[str, Any] | None = None) -> list[tuple[str, Sheet, float]]:
    """Semua lembar: (nama berkas, lembar, faktor pengembali ke skala 1:1). `fits`: kecocokan barang terpilih per komponen."""
    names = {c.ref: c.label for c in placed}
    for r in P["components"]:
        names.setdefault(r["ref"], registry.get(r["cid"])["short"])
    inside = [p for p in pieces if p.kind != "external"]
    if P["meta"]["method"] == "laser_cut":
        total = 4
        sheets = [("1-rakitan", assembly_sheet(inside, parts, placed, P, meta, 1, total, fits))]
        sheets += [(f"{i + 2}-{n}", s) for i, (n, s) in enumerate(zip(("panel-depan-belakang", "panel-samping", "panel-atas-bawah"), panel_sheets(parts, P, names, meta, 2, total)))]
        return [(n, s, 1.0) for n, s in sheets]
    total = 3 + (1 if P["feet"] else 0) if "cover" in parts and "body" in parts else 1 + len(parts)
    sheets = [("1-rakitan", assembly_sheet(inside, parts, placed, P, meta, 1, total, fits))]
    if "body" in parts and "cover" in parts:
        sheets.append(("2-badan", body_sheet(parts["body"], P, names, meta, 2, total)))
        sheets.append(("3-tutup", cover_sheet(parts["cover"], P, names, meta, 3, total)))
        if P["feet"]:
            f = P["feet"]
            foot = parts["foot_right"]
            sheets.append(("4-kaki", simple_sheet("Kaki, cetak dua buah", [("Dari samping", foot, VIEW["right"]), ("Dari bawah", foot, VIEW["bottom"]), ("Dari depan", foot, VIEW["front"])], meta, 4, total,
                           f"Dua lubang Ø{num(f['hole'])} tembus, kepala baut Ø{num(f['head_d'])} dalam {num(f['head_h'])}. Baut M3 × 16 dari bawah, mur di dalam casing.")))
    else:                                                      # kode desain yang diubah boleh punya susunan bagian sendiri
        for i, (n, part) in enumerate(parts.items()):
            sheets.append((f"{i + 2}-{n}", simple_sheet(LABELS.get(n, n), [("Depan", part, VIEW["front"]), ("Kanan", part, VIEW["right"]), ("Atas", part, VIEW["top"])], meta, i + 2, total)))
    return [(n, s, 1.0) for n, s in sheets]
