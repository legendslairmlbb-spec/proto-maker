"""Diagram pengkabelan otomatis dari graph rangkaian.

Komponen disusun menurut aliran daya dari kiri ke kanan. Tiap sambungan dicari
jalurnya dengan A* di atas petak 2,5 mm: boleh bersilangan tegak lurus dengan
kabel lain, tidak boleh berimpit atau menembus komponen. Net dengan banyak pin
(biasanya GND) ditandai label supaya diagram tetap terbaca.
"""

from __future__ import annotations

import heapq
from html import escape
from typing import Any

from .graph import Circuit, Net

G = 2.5                      # ukuran petak, mm
ROW = 5.0                    # jarak antar pin
HEAD = 11.0
WIDTH = 42.5
RANK = {
    "solar": 0, "adaptor": 0, "solar_jack": 1, "power_jack": 1, "usb_port": 1, "diode": 2, "holder": 2, "fuse": 2, "charger": 3, "switch": 4, "boost": 5, "boost5": 5, "buck": 5,
    "mcu": 6, "divider": 7, "pullup": 7, "driver": 7, "flyback": 8, "amp": 7, "relay": 8, "button": 7,
}
LABEL_MIN = 5                # net dengan pin sebanyak ini ditulis sebagai label
PX = 3.7                     # piksel per mm di layar


def _rank(slot: str) -> int:
    return RANK.get(slot, 9)


class Block:
    def __init__(self, ref: str, node, col: int) -> None:
        self.ref, self.node, self.col = ref, node, col
        self.left: list[str] = []
        self.right: list[str] = []
        self.x = self.y = 0.0

    @property
    def h(self) -> float:
        return HEAD + ROW * max(len(self.left), len(self.right), 1) + 1.5

    def pin(self, name: str) -> tuple[float, float, int]:
        """Titik sambung pin: x, y (dari atas), dan arah keluar (-1 kiri, 1 kanan)."""
        if name in self.left:
            return self.x, self.y + HEAD + ROW * (self.left.index(name) + 0.5) - 1.0, -1
        return self.x + WIDTH, self.y + HEAD + ROW * (self.right.index(name) + 0.5) - 1.0, 1


def _snap(v: float) -> float:
    return round(v / G) * G


def _columns(nodes: list, count: int) -> list[int]:
    """Bagi komponen yang sudah berurutan menurut aliran daya menjadi `count` kolom yang tingginya seimbang."""
    size = [HEAD + ROW * max(2, (len(n.comp["pins"]) + 1) // 2) + 12 for n in nodes]
    total = [0.0]
    for v in size:
        total.append(total[-1] + v)
    n = len(nodes)
    INF = float("inf")
    best = [[INF] * (n + 1) for _ in range(count + 1)]
    cut = [[0] * (n + 1) for _ in range(count + 1)]
    best[0][0] = 0.0
    for k in range(1, count + 1):
        for i in range(1, n + 1):
            for j in range(k - 1, i):
                v = max(best[k - 1][j], total[i] - total[j])
                if v < best[k][i]:
                    best[k][i], cut[k][i] = v, j
    out, i = [0] * n, n
    for k in range(count, 0, -1):
        j = cut[k][i]
        for q in range(j, i):
            out[q] = k - 1
        i = j
    return out


def layout(c: Circuit) -> tuple[list[Block], float, float]:
    nodes = sorted(c.nodes.values(), key=lambda n: _rank(n.slot))
    count = max(1, min(3, round(len(nodes) ** 0.5 + 0.15)))
    blocks = {n.ref: Block(n.ref, n, col) for n, col in zip(nodes, _columns(nodes, count))}
    cols: dict[int, list[Block]] = {}
    for b in blocks.values():
        cols.setdefault(b.col, []).append(b)

    nets = list(c.nets.values())
    near: dict[str, set[str]] = {r: set() for r in blocks}
    for n in nets:
        if len(n.pins) < LABEL_MIN:
            for a, _ in n.pins:
                near[a] |= {b for b, _ in n.pins if b != a}
    # Urutan dalam kolom: rata-rata posisi tetangga, beberapa putaran.
    pos = {b.ref: i for col in cols.values() for i, b in enumerate(col)}
    for _ in range(8):
        for col in cols.values():
            size = len(col)
            col.sort(key=lambda b: (sum(pos[q] / max(1, len(cols[blocks[q].col]) - 1 or 1) for q in near[b.ref]) / len(near[b.ref]) if near[b.ref] else pos[b.ref] / size))
            for i, b in enumerate(col):
                pos[b.ref] = i

    # Sisi pin: menghadap kolom tempat pasangannya berada.
    for b in blocks.values():
        wired = [(p, n) for n in nets for r, p in n.pins if r == b.ref]
        order = {p["name"]: i for i, p in enumerate(b.node.comp["pins"])}
        for name, n in sorted(wired, key=lambda q: order.get(q[0], 99)):
            others = [blocks[r].col for r, _ in n.pins if r != b.ref]
            lean = sum((o > b.col) - (o < b.col) for o in others)
            if lean == 0:                                     # sekolom: keluar ke sisi yang sama supaya kabelnya pendek
                lean = 1 if b.col < max(cols) or len(cols) == 1 else -1
            (b.right if lean > 0 else b.left).append(name)

    gap_x, gap_y, edge = 32.5, 12.5, 5.0
    height = max(sum(b.h for b in col) + gap_y * (len(col) - 1) for col in cols.values())
    x = edge
    for i in sorted(cols):
        col = cols[i]
        y = edge + 2.5 + (height - sum(b.h for b in col) - gap_y * (len(col) - 1)) / 2
        for b in col:
            b.x, b.y = _snap(x), _snap(y)
            y += b.h + gap_y
        x += WIDTH + gap_x
    # Pin harus jatuh tepat di petak supaya kabel lurus.
    for b in blocks.values():
        first = b.y + HEAD + ROW * 0.5 - 1.0
        b.y += _snap(first) - first
    return list(blocks.values()), x - gap_x + edge, max(b.y + b.h for b in blocks.values()) + edge + 2.5


def _route(blocks: list[Block], nets: list[Net], w: float, h: float, labelled: list[Net] = ()) -> dict[str, list[list[tuple[int, int]]]]:
    nx, ny = int(w / G) + 1, int(h / G) + 1
    wall = [[False] * ny for _ in range(nx)]
    by = {b.ref: b for b in blocks}
    for b in blocks:
        for i in range(max(0, int(b.x / G)), min(nx, int((b.x + WIDTH) / G) + 2)):
            for j in range(max(0, int((b.y - 1) / G)), min(ny, int((b.y + b.h + 1) / G) + 2)):
                if b.x - 0.1 <= i * G <= b.x + WIDTH + 0.1 and b.y - 1.4 <= j * G <= b.y + b.h + 1.4:
                    wall[i][j] = True
    for n in labelled:                                        # ruang tulisan label di depan pin
        for r, p in n.pins:
            x, y, d = by[r].pin(p)
            for k in range(1, 3 + int(len(n.name) * 1.7 / G)):
                i, j = round(x / G) + d * k, round(y / G)
                if 0 <= i < nx and 0 <= j < ny:
                    wall[i][j] = True
    hor: dict[tuple[int, int], str] = {}
    ver: dict[tuple[int, int], str] = {}
    lead: dict[tuple[int, int], str] = {}                    # petak di depan pin hanya untuk net pin itu
    ends: dict[str, list[tuple[int, int, int]]] = {}
    for n in nets:
        for r, p in n.pins:
            x, y, d = by[r].pin(p)
            i, j = round(x / G) + d, round(y / G)
            ends.setdefault(n.id, []).append((i, j, d))
            for k in range(2):
                lead[(i + d * k, j)] = n.id
    out: dict[str, list[list[tuple[int, int]]]] = {}
    span = lambda n: max(i for i, _, _ in ends[n.id]) - min(i for i, _, _ in ends[n.id])      # noqa: E731
    for n in sorted(nets, key=span):
        pts = ends[n.id]
        tree = {(pts[0][0], pts[0][1])}
        paths: list[list[tuple[int, int]]] = []
        for i, j, _d in sorted(pts[1:], key=lambda q: abs(q[0] - pts[0][0]) + abs(q[1] - pts[0][1])):
            path = _astar((i, j), tree, wall, hor, ver, lead, n.id, nx, ny)
            if path is None:
                continue
            paths.append(path)
            tree.update(path)
            for (a, b), (c, d) in zip(path, path[1:]):
                target = hor if b == d else ver
                target[(a, b)] = target[(c, d)] = n.id
        for i, j, d in pts:
            hor[(i, j)] = n.id
        out[n.id] = paths
    return out


def _astar(start, goals, wall, hor, ver, lead, nid, nx, ny):
    if start in goals:
        return [start]
    gi = [g[0] for g in goals]
    gj = [g[1] for g in goals]
    i0, i1, j0, j1 = min(gi), max(gi), min(gj), max(gj)

    def guess(i, j):
        return max(i0 - i, 0, i - i1) + max(j0 - j, 0, j - j1)

    heap = [(guess(*start), 0.0, start, 0, None)]
    seen: dict[tuple[tuple[int, int], int], float] = {}
    parent: dict[tuple[tuple[int, int], int], Any] = {}
    while heap:
        _, cost, cell, direction, prev = heapq.heappop(heap)
        key = (cell, direction)
        if key in seen:
            continue
        seen[key] = cost
        parent[key] = prev
        if cell in goals and cell != start:
            path, k = [], key
            while k:
                path.append(k[0])
                k = parent[k]
            return path
        i, j = cell
        for di, dj, nd in ((1, 0, 1), (-1, 0, 1), (0, 1, 2), (0, -1, 2)):
            a, b = i + di, j + dj
            if not (0 <= a < nx and 0 <= b < ny) or wall[a][b]:
                continue
            if lead.get((a, b), nid) != nid:
                continue
            same = hor if nd == 1 else ver
            cross = ver if nd == 1 else hor
            if same.get((a, b), nid) != nid or same.get((i, j), nid) != nid:
                continue
            turn = direction not in (0, nd)
            if turn and cross.get((i, j), nid) != nid and (hor.get((i, j), nid) != nid or ver.get((i, j), nid) != nid):
                continue
            step = 1.0 + (1.6 if turn else 0) + (3.0 if cross.get((a, b), nid) != nid else 0)
            # Menjauh sedikit dari kabel sejajar supaya garis tidak berdempetan.
            for q in (((a, b + 1), (a, b - 1)) if nd == 1 else ((a + 1, b), (a - 1, b))):
                if same.get(q, nid) != nid:
                    step += 0.35
            k2 = ((a, b), nd)
            if k2 not in seen:
                heapq.heappush(heap, (cost + step + guess(a, b), cost + step, (a, b), nd, key))
    return None


def _simplify(path: list[tuple[int, int]]) -> list[tuple[float, float]]:
    out = [path[0]]
    for a, b, c in zip(path, path[1:], path[2:]):
        if (b[0] - a[0], b[1] - a[1]) != (c[0] - b[0], c[1] - b[1]):
            out.append(b)
    out.append(path[-1])
    return [(i * G, j * G) for i, j in out]


def build(c: Circuit) -> dict[str, Any]:
    """Hasil: ukuran, balok, kabel (garis patah), titik cabang, dan label."""
    blocks, w, h = layout(c)
    wired = [n for n in c.nets.values() if len(n.pins) >= 2]
    lined = [n for n in wired if len(n.pins) < LABEL_MIN]
    routes = _route(blocks, lined, w, h, [n for n in wired if len(n.pins) >= LABEL_MIN])
    by = {b.ref: b for b in blocks}
    wires, dots, tags = [], [], []
    for n in wired:
        stubs = []
        for r, p in n.pins:
            x, y, d = by[r].pin(p)
            stubs.append((x, y, d))
        paths = routes.get(n.id)
        need = len(n.pins) - 1
        if paths is None or len(paths) < need:                # terlalu banyak pin atau jalurnya buntu: pakai label
            for x, y, d in stubs:
                wires.append({"net": n.id, "pts": [(x, y), (x + d * 4, y)]})
                tags.append({"net": n.id, "x": x + d * 4, "y": y, "dir": d, "text": n.name})
            continue
        lines = [_simplify(p) for p in paths if len(p) > 1]
        for x, y, d in stubs:
            wires.append({"net": n.id, "pts": [(x, y), (round(x / G) * G + d * G, y)]})
        wires += [{"net": n.id, "pts": q} for q in lines]
        for k, p in enumerate(paths):
            if k and len(p) > 1:
                dots.append({"net": n.id, "x": p[0][0] * G, "y": p[0][1] * G})
        for k, p in enumerate(paths[1:], 1):
            end = p[0] if p[0] in {q for s in paths[:k] for q in s} else p[-1]
            dots.append({"net": n.id, "x": end[0] * G, "y": end[1] * G})
    # titik cabang hanya di sel yang memang dilewati minimal tiga arah
    arms: dict[tuple[str, float, float], set] = {}
    for q in wires:
        for (x0, y0), (x1, y1) in zip(q["pts"], q["pts"][1:]):
            for x, y, ox, oy in ((x0, y0, x1, y1), (x1, y1, x0, y0)):
                arms.setdefault((q["net"], round(x, 2), round(y, 2)), set()).add(((ox > x) - (ox < x), (oy > y) - (oy < y)))
            for d in dots:
                if d["net"] == q["net"] and (min(x0, x1) < d["x"] < max(x0, x1) and abs(d["y"] - y0) < 0.01 and y0 == y1 or min(y0, y1) < d["y"] < max(y0, y1) and abs(d["x"] - x0) < 0.01 and x0 == x1):
                    arms.setdefault((d["net"], round(d["x"], 2), round(d["y"], 2)), set()).update({(1, 0), (-1, 0)} if y0 == y1 else {(0, 1), (0, -1)})
    keep, seen = [], set()
    for d in dots:
        k = (d["net"], round(d["x"], 2), round(d["y"], 2))
        if k not in seen and len(arms.get(k, ())) >= 3:
            seen.add(k)
            keep.append(d)
    return {
        "w": w, "h": h, "wires": wires, "dots": keep, "tags": tags,
        "blocks": [{"ref": b.ref, "label": b.node.label, "name": b.node.comp["short"], "note": f"setel ke {b.node.set_v:g} V" if b.node.set_v else b.node.note, "x": b.x, "y": b.y, "w": WIDTH, "h": b.h,
                    "pins": [{"name": p, "x": b.pin(p)[0], "y": b.pin(p)[1], "dir": b.pin(p)[2]} for p in b.left + b.right]} for b in blocks],
        "nets": {n.id: {"name": n.name, "color": n.color, "kind": n.kind} for n in c.nets.values()},
    }


def short_pin(name: str) -> str:
    return name.split(" (")[0]


def to_svg(d: dict[str, Any], size: str = "") -> str:
    """SVG interaktif: tiap kabel dan komponen membawa data-net atau data-ref untuk penyorotan di situs.

    Satuannya piksel pada ukuran asli (PX per mm), jadi tulisan terkecil 11 px kalau diagram tidak dikecilkan.
    """
    f = lambda v: f"{v * PX:.1f}".rstrip("0").rstrip(".") or "0"           # noqa: E731
    o = [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {f(d["w"])} {f(d["h"])}" {size} role="img" aria-label="Diagram pengkabelan" font-family="inherit, Helvetica, Arial, sans-serif">']
    for q in d["wires"]:
        n = d["nets"][q["net"]]
        o.append(f'<path class="wire" data-net="{escape(q["net"])}" d="M{"L".join(f"{f(x)} {f(y)}" for x, y in q["pts"])}" fill="none" stroke="{n["color"]}" stroke-width="2.5" stroke-linejoin="round" stroke-linecap="round"/>')
    for q in d["dots"]:
        o.append(f'<circle class="dot" data-net="{escape(q["net"])}" cx="{f(q["x"])}" cy="{f(q["y"])}" r="3.7" fill="{d["nets"][q["net"]]["color"]}"/>')
    for t in d["tags"]:
        o.append(f'<text class="tag" data-net="{escape(t["net"])}" x="{f(t["x"] + t["dir"])}" y="{f(t["y"] + 1.0)}" font-size="11" font-weight="600" text-anchor="{"start" if t["dir"] > 0 else "end"}" fill="#15181b">{escape(t["text"])}</text>')
    for b in d["blocks"]:
        o.append(f'<g class="block" data-ref="{escape(b["ref"])}"><rect x="{f(b["x"])}" y="{f(b["y"])}" width="{f(b["w"])}" height="{f(b["h"])}" rx="5" fill="#fff" stroke="#15181b" stroke-width="1.3"/>')
        o.append(f'<text x="{f(b["x"] + b["w"] / 2)}" y="{f(b["y"] + 4.7)}" font-size="12.5" font-weight="600" text-anchor="middle" fill="#15181b">{escape(_cut(b["label"], 22))}</text>')
        o.append(f'<text x="{f(b["x"] + b["w"] / 2)}" y="{f(b["y"] + 8.6)}" font-size="11" text-anchor="middle" fill="#525c56">{escape(_cut(b["ref"] + ", " + (b["note"] or b["name"]), 25))}</text>')
        for p in b["pins"]:
            o.append(f'<text x="{f(p["x"] - p["dir"] * 1.6)}" y="{f(p["y"] + 1.0)}" font-size="11" text-anchor="{"end" if p["dir"] > 0 else "start"}" fill="#15181b">{escape(short_pin(p["name"]))}</text>')
        o.append("</g>")
    o.append("</svg>")
    return "".join(o)


def _cut(s: str, n: int) -> str:
    return s if len(s) <= n else s[: n - 1].rstrip() + "…"
