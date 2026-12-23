"""Penata letak: posisi komponen + ukuran casing, dihitung dari dimensi registry.

Model ruang (mm). Rongga dalam casing adalah balok [0,W] x [0,D] x [0,H]:
  x ke kanan dilihat dari depan, y dari depan ke belakang, z ke atas.
Komponen menempel pada salah satu dari enam sisi rongga. Papan elektronik
menempel di tutup belakang, jadi seluruh perakitan kabel dilakukan di satu
bidang datar sebelum casing ditutup.

Pencarian: untuk tiap calon lebar dan kedalaman, tinggi dinaikkan sampai semua
komponen muat tanpa tumpang tindih; kombinasi dengan volume terkecil dipilih.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

import numpy as np

from ..circuit.graph import Circuit
from ..registry import registry
from ..spec.schema import Spec

BRACKET = 1.6          # tebal dinding penahan papan


class LayoutError(ValueError):
    pass


@dataclass
class Item:
    ref: str
    cid: str
    kind: str                       # fan | snap | nut | window | board | holder | light | flange | surface
    faces: list[str]
    su: float                       # tapak pada bidang pasang, searah u
    sv: float
    depth: float                    # masuk ke rongga
    port: str | None = None         # sisi tapak tempat port berada (u-)
    role: str = ""
    hot: bool = False
    pos: dict[str, Any] = field(default_factory=dict)


def items_from(circuit: Circuit, spec: Spec, rules: dict[str, float]) -> tuple[list[Item], list[str], list[str]]:
    """Ubah node rangkaian menjadi benda yang harus ditempatkan. Hasil juga: ref di luar casing dan ref segaris kabel."""
    c = rules["clear"]
    pad = 2 * (BRACKET + c)
    inside: list[Item] = []
    outside: list[str] = []
    inline: list[str] = []
    for n in circuit.nodes.values():
        comp, m = n.comp, n.comp["mount"]
        d, kind = comp["dims"], m["type"]
        if kind in ("inline", "fastener", "in_holder", "material"):
            inline.append(n.ref)
        elif kind == "external":
            outside.append(n.ref)
        elif kind == "surface":
            inside.append(Item(n.ref, n.component_id, "surface", list(m["faces"]), d["w"], d["h"], 0.0, role=n.slot))
        elif kind == "fan":
            inside.append(Item(n.ref, n.component_id, "fan", ["front"], d["w"] + 1.0, d["h"] + 1.0, d["d"] + 1.0, role=n.slot))
        elif kind == "light":
            inside.append(Item(n.ref, n.component_id, "light", ["front"], m["window"]["w"] + 6, m["window"]["h"] + 6, d["d"] + 1, role=n.slot))
        elif kind == "snap":
            faces = ["front", "right", "back"] if spec.has("airflow", "sound", "light") else ["right", "front", "back"]
            inside.append(Item(n.ref, n.component_id, "snap", faces, m["bezel"]["w"] + 3, m["bezel"]["h"] + 3, m["depth_in"] + 5, role=n.slot))
        elif kind == "nut":
            k = m["keep_d"] + 2
            inside.append(Item(n.ref, n.component_id, "nut", list(m["faces"]), k, k, m["depth_in"] + 5, role=n.slot))
        elif kind == "flange":
            inside.append(Item(n.ref, n.component_id, "flange", list(m["faces"]), m["flange"]["w"] + 4, m["flange"]["h"] + 6, m["depth_in"] + 6, role=n.slot))
        elif kind == "window":
            extra = pad if m["fix"] != "posts" else 2.0
            faces = list(m["faces"])
            if spec.pose == "wall":
                faces = [f for f in faces if f != "bottom"] + (["bottom"] if "bottom" in faces else [])
            inside.append(Item(n.ref, n.component_id, "window", faces, m["pcb"]["w"] + extra, m["pcb"]["h"] + extra, m["depth_in"] + 2, role=n.slot))
        elif kind == "holder":
            inside.append(Item(n.ref, n.component_id, "holder", ["back"], d["w"] + pad, d["h"] + pad + 4, m.get("lift", 0) + d["d"] + 1.5, role=n.slot))
        elif kind == "board":
            port = "u-" if m.get("port") else None
            su = d["w"] + (pad / 2 + 0.6 if port else pad)
            inside.append(Item(n.ref, n.component_id, "board", ["back"], su, d["h"] + pad, m["lift"] + d["d"] + 2.0, port=port, role=n.slot, hot=bool(m.get("hot"))))
        else:
            raise LayoutError(f"Cara pasang “{kind}” belum dikenal untuk {comp['name']}")
    glands = [n for n in circuit.nodes.values() if n.comp["mount"].get("via") == "gland-pg7"]
    for i, n in enumerate(glands):
        m = registry.get("gland-pg7")["mount"]
        faces = ["right", "left", "back"] if spec.pose == "standing" else ["bottom", "right", "left"]
        inside.append(Item(f"G{i + 1}", "gland-pg7", "nut", faces, m["keep_d"] + 2, m["keep_d"] + 2, m["depth_in"] + 6, role=n.ref))
    return inside, outside, inline


class Space:
    """Rongga dengan daftar balok yang sudah terisi."""

    def __init__(self, W: float, D: float, H: float) -> None:
        self.W, self.D, self.H = W, D, H
        self.boxes: list[tuple[float, float, float, float, float, float]] = []

    def add(self, x0, x1, y0, y1, z0, z1) -> None:
        self.boxes.append((x0, x1, y0, y1, z0, z1))

    def free(self, x0, x1, y0, y1, z0, z1, eps: float = 1e-6) -> bool:
        if x0 < -eps or y0 < -eps or z0 < -eps or x1 > self.W + eps or y1 > self.D + eps or z1 > self.H + eps:
            return False
        return not any(x0 < b[1] - eps and x1 > b[0] + eps and y0 < b[3] - eps and y1 > b[2] + eps and z0 < b[5] - eps and z1 > b[4] + eps for b in self.boxes)

    def scan(self, axes: str, sa: float, sb: float, fixed: tuple[float, float], step: float, cost) -> tuple[float, float] | None:
        """Cari sudut (a,b) termurah untuk tapak sa x sb pada bidang `axes` ("xz", "yz", "xy")."""
        limits = {"x": self.W, "y": self.D, "z": self.H}
        third = ({"x", "y", "z"} - set(axes)).pop()
        idx = {"x": 0, "y": 2, "z": 4}
        A, B = limits[axes[0]] - sa, limits[axes[1]] - sb
        if A < -1e-6 or B < -1e-6 or fixed[1] - fixed[0] > limits[third] + 1e-6 or fixed[0] < -1e-6:
            return None
        a = np.unique(np.append(np.arange(0, A + 1e-9, step), max(A, 0.0)))
        b = np.unique(np.append(np.arange(0, B + 1e-9, step), max(B, 0.0)))
        ga, gb = np.meshgrid(a, b, indexing="ij")
        bad = np.zeros(ga.shape, bool)
        for box in self.boxes:
            if fixed[0] < box[idx[third] + 1] - 1e-6 and fixed[1] > box[idx[third]] + 1e-6:
                a0, a1, b0, b1 = box[idx[axes[0]]], box[idx[axes[0]] + 1], box[idx[axes[1]]], box[idx[axes[1]] + 1]
                bad |= (ga < a1 - 1e-6) & (ga + sa > a0 + 1e-6) & (gb < b1 - 1e-6) & (gb + sb > b0 + 1e-6)
        if bad.all():
            return None
        c = np.where(bad, np.inf, cost(ga, gb))
        i, j = np.unravel_index(int(np.argmin(c)), c.shape)
        if not np.isfinite(c[i, j]):                          # ada ruang kosong, tapi tidak satu pun memenuhi syarat biaya
            return None
        return float(ga[i, j]), float(gb[i, j])


def _attempt(items: list[Item], W: float, D: float, H: float, o: dict[str, Any]) -> dict[str, Any] | None:
    s = Space(W, D, H)
    post = o["post"]
    for x in (0, W - post):
        for z in (0, H - post):
            s.add(x, x + post, 0, D, z, z + post)
    if o["bottom_clear"]:
        s.add(0, W, 0, D, 0, o["bottom_clear"])
    if o["feet"]:                                             # mur sekrup kaki menonjol di lantai casing
        for x in (17.0 - o["t"], W - 17.0 + o["t"]):
            for y in foot_rows(D):
                s.add(x - 4.2, x + 4.2, y - 4.2, y + 4.2, 0, 5.6)

    placed: dict[str, dict[str, Any]] = {}
    duct = None
    gap = o["gap"]

    # ---------- panel depan: baris-baris di tengah, yang terbesar di atas ----------
    front = [i for i in items if i.kind in ("fan", "light") or (i.faces[0] == "front")]
    heroes = [i for i in front if i.kind in ("fan", "light") or i.role in ("speaker", "display")]
    if not heroes and front:
        heroes = [max(front, key=lambda i: i.su * i.sv)]
    rest = [i for i in front if i not in heroes]
    heroes.sort(key=lambda i: (i.kind not in ("fan", "light"), i.role != "display", -i.su * i.sv))
    rows: list[list[Item]] = []
    for group in (heroes, rest):
        for it in sorted(group, key=lambda i: 0) if group is heroes else sorted(group, key=lambda i: -i.sv):
            fits = rows and it.kind not in ("fan", "light") and rows[-1][0].kind not in ("fan", "light") and (rows[-1][0].role == it.role or it in rest and rows[-1][0] in rest) \
                and sum(x.su for x in rows[-1]) + it.su + gap * len(rows[-1]) <= W - 2
            if fits:
                rows[-1].append(it)
            else:
                rows.append([it])
    z_top = roof = H                                          # roof: batas atas daerah yang dinding belakangnya masih bebas
    for row in rows:
        width = sum(i.su for i in row) + gap * (len(row) - 1)
        height = max(i.sv for i in row)
        if width > W + 1e-6:
            return None
        x = (W - width) / 2
        z1 = z_top - (0.6 if z_top == H else gap)
        if x < post and z1 > H - post:                       # jangan menabrak tiang sekrup pojok
            z1 = min(z1, H - post - 0.4)
        if z1 - height < 0:
            return None
        for it in row:
            z0 = z1 - height + (height - it.sv) / 2
            if it.kind == "light":
                if not s.free(x, x + it.su, 0, D, z0, z0 + it.sv):
                    return None
                s.add(x, x + it.su, 0, D, z0, z0 + it.sv)     # jalur cahaya tidak boleh terhalang
            else:
                if not s.free(x, x + it.su, 0, it.depth, z0, z0 + it.sv):
                    return None
                s.add(x, x + it.su, 0, it.depth, z0, z0 + it.sv)
            placed[it.ref] = {"face": "front", "a": x + it.su / 2, "b": z0 + it.sv / 2, "rot": 0}
            x += it.su + gap
        z_top = z1 - height
        if row[0].kind == "light":
            roof = z_top
        if row[0].kind == "fan":
            div = z_top - 0.8 - o["divider"]
            if div < 0:
                return None
            others = [i for i in items if i not in row]
            if others:
                duct = {"z": round(div, 2)}
                s.add(0, W, 0, D, div, H)                     # zona udara: hanya untuk kipas
                z_top = roof = div
            elif z_top > 12:
                return None

    # ---------- lubang kunci untuk digantung di dinding, di bawah jalur udara atau cahaya ----------
    hang = None
    if o["wall_mount"]:
        hang = min(H - max(post, 6.0), roof) - 9.0
        off = min((W + 2 * o["t"]) / 2 - 24, 30.0) if W + 2 * o["t"] > 70 else 0.0
        for sign in ((-1, 1) if off else (0,)):
            spot = (W / 2 + sign * off - 6, W / 2 + sign * off + 6, D - 6, D, hang - 6, hang + 9)
            if not s.free(*spot):
                return None
            s.add(*spot)

    # ---------- komponen panel di sisi lain ----------
    panel = [i for i in items if i.ref not in placed and i.kind in ("snap", "nut", "window", "flange", "surface")]
    for it in sorted(panel, key=lambda i: -i.su * i.sv * i.depth):
        done = False
        for face in it.faces:
            if it.kind == "surface":
                room = {"top": (W, D), "back": (W, H)}[face]
                if it.su <= room[0] + 2 and it.sv <= room[1] + 2:
                    placed[it.ref] = {"face": face, "a": W / 2, "b": room[1] / 2, "rot": 0}
                    done = True
                break
            if face in ("right", "left"):
                x0, x1 = (W - it.depth, W) if face == "right" else (0, it.depth)
                p = s.scan("yz", it.su, it.sv, (x0, x1), 1.5, lambda a, b: b + 0.4 * np.abs(a + it.su / 2 - D / 2))
                if p:
                    s.add(x0, x1, p[0], p[0] + it.su, p[1], p[1] + it.sv)
                    placed[it.ref] = {"face": face, "a": p[0] + it.su / 2, "b": p[1] + it.sv / 2, "rot": 0}
                    done = True
            elif face in ("back", "front"):                   # belakang: dekat pojok kanan bawah; depan: di tengah, di bawah komponen utama
                y0, y1 = (D - it.depth, D) if face == "back" else (0, it.depth)
                p = s.scan("xz", it.su, it.sv, (y0, y1), 1.5, (lambda a, b: 0.6 * b + 0.3 * np.abs(a + it.su / 2 - W)) if face == "back" else (lambda a, b: np.abs(a + it.su / 2 - W / 2) - b))
                if p:
                    s.add(p[0], p[0] + it.su, y0, y1, p[1], p[1] + it.sv)
                    placed[it.ref] = {"face": face, "a": p[0] + it.su / 2, "b": p[1] + it.sv / 2, "rot": 0}
                    done = True
            elif face in ("top", "bottom"):
                z0, z1 = (H - it.depth, H) if face == "top" else (0, it.depth)
                if face == "top" and duct:
                    continue
                p = s.scan("xy", it.su, it.sv, (z0, z1), 1.5, lambda a, b: np.abs(a + it.su / 2 - W / 2) + np.abs(b + it.sv / 2 - D / 2))
                if p:
                    s.add(p[0], p[0] + it.su, p[1], p[1] + it.sv, z0, z1)
                    placed[it.ref] = {"face": face, "a": p[0] + it.su / 2, "b": p[1] + it.sv / 2, "rot": 0}
                    done = True
            if done:
                break
        if not done:
            return None

    # ---------- papan dan baterai di tutup belakang ----------
    boards = [i for i in items if i.ref not in placed and i.kind in ("board", "holder")]
    taken = list(s.boxes)
    for order in (lambda i: (i.port is None, -i.su * i.sv), lambda i: -i.su * i.sv):      # port dulu; bila mentok, yang terbesar dulu
        s.boxes = list(taken)
        spots = _boards(s, sorted(boards, key=order), W, D, o["wire_gap"])
        if spots is not None:
            return {"placed": {**placed, **spots}, "duct": duct, "hang": hang, "boxes": s.boxes}
    return None


def _boards(s: Space, boards: list[Item], W: float, D: float, m: float) -> dict[str, dict[str, Any]] | None:
    out: dict[str, dict[str, Any]] = {}
    for it in boards:
        fixed = (D - it.depth, D)
        best = None
        if it.port:
            for face, rot in (("right", 180), ("left", 0)):
                wall_x = W - it.su if face == "right" else 0.0
                if wall_x < 0:
                    continue
                p = s.scan("xz", it.su, it.sv, fixed, 1.0, lambda a, b, q=wall_x: np.where(np.abs(a - q) < 1e-6, b, np.inf))
                if p:
                    best = (p, rot, it.su, it.sv, face)
                    break
        else:
            for rot, su, sv in ((0, it.su, it.sv), (90, it.sv, it.su)):
                p = s.scan("xz", su, sv, fixed, 1.0, lambda a, b: b + 0.02 * a)
                if p and (best is None or p[1] + sv < best[0][1] + best[3] - 1e-6):
                    best = (p, rot, su, sv, None)
        if best is None:
            return None
        p, rot, su, sv, face = best
        s.add(p[0] - m, p[0] + su + m, fixed[0], fixed[1], p[1] - m, p[1] + sv + m)
        cx, cz = p[0] + su / 2, p[1] + sv / 2
        if it.port:                                           # sisi port menempel di dinding, tanpa penahan
            half = registry.get(it.cid)["dims"]["w"] / 2 + 0.6
            cx = W - half if face == "right" else half
        out[it.ref] = {"face": "cover", "a": cx, "b": cz, "rot": rot, "port_face": face}
    return out


def _cost(W: float, H: float, D: float, t: float, tf: float, tc: float) -> float:
    """Volume luar, dengan denda untuk bentuk yang terlalu jangkung atau terlalu gepeng."""
    w, h = W + 2 * t, H + 2 * t
    return w * h * (D + tf + tc) / 1e5 * (1 + 0.25 * (max(0.0, h / w - 1.7) + max(0.0, w / h - 2.2)))


def foot_rows(D: float) -> tuple[float, float]:
    """Dua baris sekrup kaki (koordinat rongga), sebisa mungkin di depan daerah papan elektronik."""
    a = 7.5
    return a, round(min(D - 7.5, max(a + 10.0, D - 30.0)), 2)


def solve(circuit: Circuit, spec: Spec, rules: dict[str, Any]) -> dict[str, Any]:
    """Hasil: ukuran rongga dan posisi semua komponen, atau LayoutError dengan alasan yang bisa dibaca."""
    items, outside, inline = items_from(circuit, spec, rules)
    if not items:
        raise LayoutError("Tidak ada komponen yang bisa ditempatkan di dalam casing")
    t, tf, tc = rules["wall"], rules["front"], rules["cover"]
    o = {"post": rules["post"], "gap": 4.0, "wire_gap": rules["wire_gap"], "divider": rules["divider"], "bottom_clear": rules["bottom_clear"],
         "wall_mount": spec.pose == "wall", "t": t, "feet": rules["feet_h"] > 0}

    lim = spec.max_dims
    extra_h = rules["handle_h"] + rules["feet_h"]
    maxW = (lim.w if lim else 1e9) - 2 * t - 2 * rules["lip"]
    maxH = (lim.h if lim else 1e9) - 2 * t - extra_h
    maxD = (lim.d if lim else 1e9) - tf - tc
    bed = rules["bed"]
    maxW, maxH, maxD = min(maxW, bed[0] - 2 * t - 2), min(maxH, bed[1] - 2 * t - 2 - rules["handle_h"]), min(maxD, bed[2] - tf - tc)

    fan = next((i for i in items if i.kind == "fan"), None)
    light = next((i for i in items if i.kind == "light"), None)
    boards = [i for i in items if i.kind in ("board", "holder")]
    front = [i for i in items if i.faces[0] == "front"]
    minW = max([max(i.su, 0) for i in front] + [min(i.su, i.sv) for i in boards] + [i.su for i in boards if i.port] + [32.0])
    minD = max([i.depth for i in items] + [16.0])
    if fan:
        minD = max(minD, fan.depth + rules["duct_gap"])
    if light:
        minD = max(minD, registry.get(light.cid)["mount"]["distance"] + light.depth)
    top_solar = next((i for i in items if i.kind == "surface"), None)
    if top_solar:
        minW, minD = max(minW, top_solar.su - 1), max(minD, top_solar.sv - tf - tc + 1)
    minD = max(minD, rules["min_depth"])
    if minW > maxW + 1e-6:
        raise LayoutError(f"Lebar minimal {minW + 2 * t:.0f} mm melebihi batas {maxW + 2 * t:.0f} mm")
    if minD > maxD + 1e-6:
        raise LayoutError(f"Kedalaman minimal {minD + tf + tc:.0f} mm melebihi batas {maxD + tf + tc:.0f} mm")

    fan_h = fan.sv + rules["divider"] + 1.4 if fan else 0
    area_boards = sum(i.su * i.sv for i in boards)
    best: tuple[float, float, float, float, dict] | None = None
    laser = rules["method"] == "laser_cut"

    def attempt(W: float, D: float, H: float) -> dict[str, Any] | None:
        q = _attempt(items, W, D, H, o)
        if q and laser:                                       # panel tipis: potongan yang berdempetan membuat ukuran ini tidak bisa dipakai
            from .params import make
            from .topologies.box_laser import conflicts
            if conflicts(make(spec, {"W": W, "D": D, "H": H, **q, "items": {i.ref: i for i in items}}, rules)):
                return None
        return q

    reach_w = 75 if not fan else 45
    topW = min(maxW, max([minW + reach_w] + [i.su + 2 * rules["post"] + 3 for i in boards]))
    for D in np.arange(minD, min(minD + 42, maxD) + 1e-6, 3.0):
        for W in np.unique(np.append(np.arange(minW, topW, 3.0), topW)):
            low = max(max((i.sv for i in front), default=0) if not fan else fan_h, area_boards / W * 0.7 + fan_h, 24.0)
            heights = [float(h) for h in np.arange(low, maxH + 1e-6, 3.0)]
            if best:
                heights = [h for h in heights if _cost(W, h, D, t, tf, tc) < best[0]]
            if not heights:
                continue
            # Makin tinggi makin longgar, jadi cukup dibagi dua sampai ketemu tinggi terkecil yang muat.
            r = attempt(float(W), float(D), heights[-1])
            if not r:
                continue
            lo, hi = 0, len(heights) - 1
            while lo < hi:
                mid = (lo + hi) // 2
                q = attempt(float(W), float(D), heights[mid])
                if q:
                    hi, r = mid, q
                else:
                    lo = mid + 1
            best = (_cost(W, heights[hi], D, t, tf, tc), float(W), float(D), heights[hi], r)
    if best is None:
        limit = f"{lim.w:.0f} × {lim.h:.0f} × {lim.d:.0f} mm" if lim else f"meja cetak {bed[0]:.0f} × {bed[1]:.0f} mm"
        raise LayoutError(f"Komponen tidak muat dalam batas {limit}")
    _, W, D, H, r = best
    return {"W": round(W, 2), "D": round(D, 2), "H": round(H, 2), "placed": r["placed"], "duct": r["duct"], "hang": r["hang"], "items": {i.ref: i for i in items}, "outside": outside, "inline": inline}
