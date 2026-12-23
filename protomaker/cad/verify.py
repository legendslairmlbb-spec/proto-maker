"""Verifikator geometri deterministik.

Semua pemeriksaan membaca solid yang benar-benar dihasilkan, bukan parameternya,
jadi kesalahan di kode topologi (termasuk kode buatan LLM) tetap tertangkap.
Setiap temuan gagal membawa `fix`, yaitu koreksi yang boleh dicoba putaran
berikutnya.
"""

from __future__ import annotations

import math
from typing import Any

import numpy as np
from build123d import CenterOf, Compound, Vector

from ..registry import registry
from ..spec.schema import Spec
from .assembly import LABELS, Placed
from .mesh import Mesh, tessellate
from .rules import MATERIAL

FINGER_GAP = 7.0          # celah gril terbesar supaya jari tidak masuk
MIN_TIP = 14.0            # derajat kemiringan sebelum terguling
MIN_OPEN = 0.52           # rasio bukaan gril terhadap lintasan bilah


def num(x: float, d: int = 1) -> str:
    return (f"{x:.{d}f}".rstrip("0").rstrip(".") if d else f"{x:.0f}").replace(".", ",")


def _hits(o: np.ndarray, d: np.ndarray, v0: np.ndarray, e1: np.ndarray, e2: np.ndarray, max_d: float) -> np.ndarray:
    """Möller–Trumbore untuk semua pasangan sinar x segitiga."""
    out = np.full(len(o), np.inf)
    if not len(v0):
        return out
    step = max(1, int(1_500_000 // len(v0)))
    for s in range(0, len(o), step):
        O, R = o[s:s + step, None], d[s:s + step, None]
        px = R[..., 1] * e2[:, 2] - R[..., 2] * e2[:, 1]
        py = R[..., 2] * e2[:, 0] - R[..., 0] * e2[:, 2]
        pz = R[..., 0] * e2[:, 1] - R[..., 1] * e2[:, 0]
        det = e1[:, 0] * px + e1[:, 1] * py + e1[:, 2] * pz
        ok = np.abs(det) > 1e-9
        inv = np.where(ok, 1 / np.where(ok, det, 1), 0)
        qx, qy, qz = O[..., 0] - v0[:, 0], O[..., 1] - v0[:, 1], O[..., 2] - v0[:, 2]
        u = (qx * px + qy * py + qz * pz) * inv
        ok &= (u >= -1e-7) & (u <= 1 + 1e-7)
        rx, ry, rz = qy * e1[:, 2] - qz * e1[:, 1], qz * e1[:, 0] - qx * e1[:, 2], qx * e1[:, 1] - qy * e1[:, 0]
        v = (R[..., 0] * rx + R[..., 1] * ry + R[..., 2] * rz) * inv
        t = (e2[:, 0] * rx + e2[:, 1] * ry + e2[:, 2] * rz) * inv
        ok &= (v >= -1e-7) & (u + v <= 1 + 1e-7) & (t > 1e-4) & (t < max_d)
        out[s:s + step] = np.where(ok, t, np.inf).min(1)
    return out


def cast(origins: np.ndarray, dirs: np.ndarray, tris: np.ndarray, max_d: float = 1e9) -> np.ndarray:
    """Jarak tabrakan pertama tiap sinar, inf bila tidak mengenai apa pun.

    Sinar yang searah dikelompokkan dan dipetakkan pada bidang tegak lurusnya,
    jadi tiap sinar hanya diuji dengan segitiga di petaknya.
    """
    out = np.full(len(origins), np.inf)
    if not len(tris) or not len(origins):
        return out
    v0, e1, e2 = tris[:, 0], tris[:, 1] - tris[:, 0], tris[:, 2] - tris[:, 0]
    key = np.round(dirs, 3)
    _, group, count = np.unique(key, axis=0, return_inverse=True, return_counts=True)
    group = group.ravel()
    loose = np.nonzero(count[group] < 12)[0]
    out[loose] = _hits(origins[loose], dirs[loose], v0, e1, e2, max_d)
    for g in np.nonzero(count >= 12)[0]:
        ids = np.nonzero(group == g)[0]
        d = dirs[ids[0]]
        a = np.cross(d, [0.0, 0.0, 1.0] if abs(d[2]) < 0.9 else [1.0, 0.0, 0.0])
        a /= np.linalg.norm(a)
        b = np.cross(d, a)
        q = np.stack([origins[ids] @ a, origins[ids] @ b], 1)
        T = np.stack([tris @ a, tris @ b], 2)
        lo, hi = T.min(1) - 1e-6, T.max(1) + 1e-6
        n = int(np.clip(math.sqrt(len(ids) / 10), 1, 22))
        q0, size = q.min(0), np.maximum(np.ptp(q, 0), 1e-6) / n
        cell = np.clip(((q - q0) / size).astype(int), 0, n - 1)
        code = cell[:, 0] * n + cell[:, 1]
        for c in np.unique(code):
            m = ids[code == c]
            r0, r1 = q[code == c].min(0), q[code == c].max(0)
            near = (lo[:, 0] <= r1[0]) & (hi[:, 0] >= r0[0]) & (lo[:, 1] <= r1[1]) & (hi[:, 1] >= r0[1])
            out[m] = _hits(origins[m], dirs[m], v0[near], e1[near], e2[near], max_d)
    return out


def sample_surface(m: Mesh, count: int, seed: int = 7) -> tuple[np.ndarray, np.ndarray]:
    rng = np.random.default_rng(seed)
    t = m.triangles.astype(np.float64)
    n = np.cross(t[:, 1] - t[:, 0], t[:, 2] - t[:, 0])
    area = np.linalg.norm(n, axis=1)
    pick = rng.choice(len(t), count, p=area / area.sum())
    a, b = rng.random(count), rng.random(count)
    flip = a + b > 1
    a[flip], b[flip] = 1 - a[flip], 1 - b[flip]
    pts = t[pick, 0] + a[:, None] * (t[pick, 1] - t[pick, 0]) + b[:, None] * (t[pick, 2] - t[pick, 0])
    return pts, n[pick] / area[pick, None]


class Verdict:
    def __init__(self) -> None:
        self.items: list[dict[str, Any]] = []

    def add(self, cid: str, status: str, title: str, detail: str, value: float | None = None, limit: float | None = None, unit: str = "", fix: dict | None = None) -> None:
        self.items.append({"id": cid, "status": status, "title": title, "detail": detail, "value": None if value is None else round(float(value), 2),
                           "limit": None if limit is None else round(float(limit), 2), "unit": unit, "fix": fix})


def _box(shape) -> np.ndarray:
    b = shape.bounding_box()
    return np.array([[b.min.X, b.min.Y, b.min.Z], [b.max.X, b.max.Y, b.max.Z]])


def _gap(a: np.ndarray, b: np.ndarray) -> float:
    d = np.maximum(0, np.maximum(a[0] - b[1], b[0] - a[1]))
    return float(np.linalg.norm(d))


def _rest(box: np.ndarray, sign: float, host) -> float:
    """Jarak dari alas komponen ke casing pada arah pasangnya (sumbu Y), diambil dari titik ketiga yang paling dekat."""
    x, z = np.meshgrid(np.linspace(box[0][0] + 0.3, box[1][0] - 0.3, 31), np.linspace(box[0][2] + 0.3, box[1][2] - 0.3, 31))
    y = box[0][1] if sign < 0 else box[1][1]
    o = np.stack([x.ravel(), np.full(x.size, y - sign * 0.2), z.ravel()], 1)
    d = np.sort(cast(o, np.tile([0.0, sign, 0.0], (len(o), 1)), tessellate(host, "#000").triangles.astype(np.float64), 40)) - 0.2
    return float(d[2]) if np.isfinite(d[2]) else 40.0


def print_estimate(part, density: float) -> dict[str, float]:
    """Massa dan waktu cetak wajar: 3 dinding (1,2 mm) padat, sisanya isian 20%."""
    v, a = part.volume, part.area
    shell = min(v, a * 1.2)
    used = shell + max(0.0, v - shell) * 0.2
    return {"volume_cm3": v / 1000, "mass_g": used / 1000 * density, "hours": used / 6.0 / 3600}


def verify(spec: Spec, P: dict[str, Any], parts: dict[str, Any], placed: list[Placed], rules: dict[str, Any], print_rotation: dict[str, tuple] | None = None) -> dict[str, Any]:
    r = Verdict()
    b = P["box"]
    inside = [c for c in placed if not c.external and c.solids]
    three_d = rules["method"] == "3d_print"
    material = MATERIAL[spec.material if three_d else "akrilik"]

    # ---------------------------------------------- 1. solid tunggal dan sah
    broken = []
    for name, p in parts.items():
        n = len(p.solids())
        if n != 1 or not p.is_valid or p.volume <= 0:
            broken.append(f"{LABELS.get(name, name)}: {n} potong terpisah" if n != 1 else f"{LABELS.get(name, name)}: geometri tidak sah")
    r.add("solid", "fail" if broken else "pass", "Setiap bagian satu benda utuh", "; ".join(broken) if broken else f"{len(parts)} {'bagian cetak' if three_d else 'panel'}, masing-masing satu solid tertutup tanpa potongan melayang.",
          fix={"op": "regenerate"} if broken else None)

    # ---------------------------------------------- 2. tabrakan
    boxes = {f"p:{k}": _box(v) for k, v in parts.items()}
    shapes: dict[str, Any] = {f"p:{k}": v for k, v in parts.items()}
    names = {f"p:{k}": LABELS.get(k, k) for k in parts}
    for c in inside:
        key = f"c:{c.ref}"
        shapes[key] = Compound([s for q in c.solids for s in q.solids()])
        boxes[key], names[key] = _box(shapes[key]), c.label
    clashes, tested = [], 0
    keys = list(shapes)
    for i, k1 in enumerate(keys):
        for k2 in keys[i + 1:]:
            if (boxes[k1][0] >= boxes[k2][1] - 1e-4).any() or (boxes[k2][0] >= boxes[k1][1] - 1e-4).any():
                continue
            tested += 1
            volume = 0.0
            for s1 in shapes[k1].solids():
                for s2 in shapes[k2].solids():
                    try:
                        common = s1.intersect(s2)
                    except Exception:            # noqa: BLE001  kernel kadang menolak muka yang berimpit persis
                        common = None
                    if common:
                        volume += sum(getattr(q, "volume", 0) or 0 for q in (common if isinstance(common, list) else [common]))
            if volume > 1.0:
                clashes.append((names[k1], names[k2], volume))
    if clashes:
        r.add("clash", "fail", "Ada benda yang saling menembus", "; ".join(f"{a} dan {c} ({num(v)} mm³)" for a, c, v in clashes[:4]), len(clashes), 0, "pasang", fix={"op": "deeper", "by": 3.0})
    else:
        r.add("clash", "pass", "Tidak ada benda yang bertabrakan", f"{tested} pasangan yang berdekatan diuji dengan irisan boolean.", 0, 0, "pasang")

    # ---------------------------------------------- 3. komponen menempel dan punya ruang
    floating = []
    for c in inside:
        host = next((parts[k] for k in ({"cover": ("cover", "back"), "back": ("cover", "back")}.get(c.face, ("body", c.face))) if k in parts), None)
        if c.face == "front" and registry.get(c.cid)["mount"]["type"] == "light":
            host = parts.get("cover") or parts.get("back")
        if host is None:
            continue
        d = min(host.distance_to(s) for q in c.solids for s in q.solids())
        if d <= 0.7 and registry.get(c.cid)["mount"]["type"] in ("fan", "board", "holder"):
            d = _rest(boxes[f"c:{c.ref}"], -1.0 if c.face == "front" else 1.0, host)      # bukan hanya terjepit dari samping, alasnya juga harus bertumpu
        if d > 0.7:
            floating.append(f"{c.label} ({num(d)} mm)")
    r.add("seated", "fail" if floating else "pass", "Semua komponen punya dudukan", "Tidak menyentuh casing: " + ", ".join(floating) if floating else f"{len(inside)} komponen berjarak di bawah 0,7 mm dari dudukannya.", fix={"op": "regenerate"} if floating else None)
    tight = []
    for i, c1 in enumerate(inside):
        for c2 in inside[i + 1:]:
            g = _gap(boxes[f"c:{c1.ref}"], boxes[f"c:{c2.ref}"])
            if g < 1.2:
                tight.append(f"{c1.label} dan {c2.label} ({num(g)} mm)")
    r.add("clearance", "warn" if tight else "pass", "Ruang antar komponen", "Terlalu rapat: " + ", ".join(tight) if tight else "Jarak antar komponen minimal 1,2 mm untuk kabel dan toleransi.", fix={"op": "looser"} if tight else None)

    # ---------------------------------------------- 4. ketebalan dan kelayakan cetak
    meshes = {k: tessellate(v, "#cccccc", 0.15, 0.4) for k, v in parts.items()}
    thin_ok = min([f["leave"] for f in P["front"] if f["op"] == "thin"] + [99.0])
    if not three_d:                                                # lembaran laser: ukur sisa bahan di antara potongan, searah bidang panel
        worst, where = 99.0, ""
        for name, m in meshes.items():
            axis = int(np.argmin(np.ptp(m.v, 0)))
            pts, n = sample_surface(m, 5000)
            side = np.abs(n[:, axis]) < 0.5
            pts, n = pts[side], n[side]
            d = cast(pts - n * 0.01, -n, m.triangles.astype(np.float64), 60)
            d = d[np.isfinite(d)]
            low = float(np.quantile(d, 0.004)) if len(d) else 99
            if low < worst:
                worst, where = low, name
        ok = worst >= rules["min_bar"] - 0.05
        r.add("thickness", "pass" if ok else "fail", "Sisa bahan antar potongan cukup", f"Bagian tersempit {num(worst)} mm ({LABELS.get(where, where)}); di bawah {num(rules['min_bar'])} mm akrilik mudah patah.", worst, rules["min_bar"], "mm", fix=None if ok else {"op": "regenerate"})
    if three_d:
        worst, where = 99.0, ""
        for name, m in meshes.items():
            pts, n = sample_surface(m, 900)
            d = cast(pts - n * 0.01, -n, m.triangles.astype(np.float64), 60)
            d = d[np.isfinite(d)]
            if thin_ok < 90:                                       # diffuser lampu memang sengaja tipis
                d = d[np.abs(d - thin_ok) > 0.12]
            low = float(np.quantile(d, 0.004)) if len(d) else 99
            if low < worst:
                worst, where = low, name
        ok = worst >= rules["min_wall"] - 0.05
        r.add("thickness", "pass" if ok else "fail", "Dinding cukup tebal", f"Bagian tertipis {num(worst)} mm ({LABELS.get(where, where)}); batas nosel {num(rules['nozzle'])} mm adalah {num(rules['min_wall'])} mm.", worst, rules["min_wall"], "mm", fix=None if ok else {"op": "thicker", "by": 0.4})

        # Muka yang menghadap ke bawah saat dicetak: jembatan pendek boleh, atap lebar butuh penyangga.
        long_bridge, spans = [], [0.0]
        for name, p in parts.items():
            rx, ry = (print_rotation or {}).get(name, (0, 0))
            q = p.rotate(_axis("x"), rx).rotate(_axis("y"), ry) if rx or ry else p
            z0 = q.bounding_box().min.Z
            for f in q.faces():
                c0 = f.center()
                if f.normal_at(c0).Z > -math.sin(math.radians(rules["max_overhang"])) or c0.Z - z0 < 0.35:
                    continue
                fb = f.bounding_box()
                span = min(fb.size.X, fb.size.Y)
                spans.append(span)
                if span > rules["max_bridge"]:
                    long_bridge.append(f"{LABELS.get(name, name)} ({num(span)} mm)")
        r.add("overhang", "warn" if long_bridge else "pass", "Bisa dicetak tanpa penyangga", "Perlu penyangga di: " + ", ".join(long_bridge[:3]) if long_bridge else f"Jembatan terpanjang {num(max(spans))} mm, masih di bawah {num(rules['max_bridge'], 0)} mm.", max(spans), rules["max_bridge"], "mm")

        too_big = []
        for name, p in parts.items():
            rx, ry = (print_rotation or {}).get(name, (0, 0))
            s = (p.rotate(_axis("x"), rx).rotate(_axis("y"), ry) if rx or ry else p).bounding_box().size
            fits = (s.X <= rules["bed"][0] and s.Y <= rules["bed"][1]) or (s.Y <= rules["bed"][0] and s.X <= rules["bed"][1])
            if not fits or s.Z > rules["bed"][2]:
                too_big.append(f"{LABELS.get(name, name)} {num(s.X, 0)} × {num(s.Y, 0)} × {num(s.Z, 0)} mm")
        r.add("bed", "fail" if too_big else "pass", "Muat di meja cetak", "Terlalu besar: " + ", ".join(too_big) if too_big else f"Semua bagian muat di {rules['bed'][0]} × {rules['bed'][1]} × {rules['bed'][2]} mm.", fix={"op": "smaller"} if too_big else None)
    else:
        sheets = [f"{LABELS.get(k, k)} {num(s[0], 0)} × {num(s[1], 0)} mm" for k, p in parts.items() for s in [sorted(tuple(p.bounding_box().size), reverse=True)] if s[0] > rules["bed"][0] or s[1] > rules["bed"][1]]
        r.add("bed", "fail" if sheets else "pass", "Panel muat di mesin laser", "Terlalu besar: " + ", ".join(sheets) if sheets else f"Semua panel muat di {rules['bed'][0]} × {rules['bed'][1]} mm.", fix={"op": "smaller"} if sheets else None)

    # ---------------------------------------------- 5. ukuran luar
    allb = np.array([boxes[f"p:{k}"] for k in parts])
    size = allb[:, 1].max(0) - allb[:, 0].min(0)
    if spec.max_dims:
        m = spec.max_dims
        over = [f"{n} {num(v, 0)} mm > {num(lim, 0)} mm" for n, v, lim in (("lebar", size[0], m.w), ("tinggi", size[2], m.h), ("tebal", size[1], m.d)) if v > lim + 0.05]
        r.add("size", "fail" if over else "pass", "Sesuai batas ukuran", "; ".join(over) if over else f"Ukuran luar {num(size[0], 0)} × {num(size[2], 0)} × {num(size[1], 0)} mm (lebar × tinggi × tebal).", fix={"op": "smaller"} if over else None)

    # ---------------------------------------------- 6. massa, titik berat, kestabilan
    mass, moment = 0.0, np.zeros(3)
    prints = {}
    for name, p in parts.items():
        est = print_estimate(p, material["density"]) if three_d else {"volume_cm3": p.volume / 1000, "mass_g": p.volume / 1000 * material["density"], "hours": 0.0}
        prints[name] = {k: round(v, 2) for k, v in est.items()}
        c = p.center(CenterOf.MASS)
        mass += est["mass_g"]
        moment += est["mass_g"] * np.array([c.X, c.Y, c.Z])
    for c in inside:
        comp = registry.get(c.cid)
        g = comp["mass_g"] + (46 * comp["spec"].get("cells", 0) if comp["class"] == "cell_holder" else 0)
        bx = boxes[f"c:{c.ref}"]
        mass += g
        moment += g * bx.mean(0)
    cg = moment / mass
    facts: dict[str, Any] = {"size": [round(float(x), 1) for x in (size[0], size[2], size[1])], "mass_g": round(mass), "cg": [round(float(x), 1) for x in cg], "prints": prints,
                             "print_mass_g": round(sum(x["mass_g"] for x in prints.values())), "print_hours": round(sum(x["hours"] for x in prints.values()), 1)}
    if spec.pose == "standing":
        base = [k for k in parts if k.startswith("foot")] or list(parts)
        y0, y1 = min(boxes[f"p:{k}"][0][1] for k in base), max(boxes[f"p:{k}"][1][1] for k in base)
        z0 = allb[:, 0].min(0)[2]
        reach, height = min(cg[1] - y0, y1 - cg[1]), cg[2] - z0
        tip = math.degrees(math.atan2(reach, height))
        ok = tip >= MIN_TIP
        ext = (P["feet"] or {}).get("ext", 0)
        r.add("stability", "pass" if ok else "fail", "Berdiri stabil", f"Terguling setelah miring {num(tip)}°, batas aman {num(MIN_TIP, 0)}°. Titik berat setinggi {num(cg[2] - z0, 0)} mm.", tip, MIN_TIP, "°",
              fix=None if ok else {"op": "feet", "ext": 14.0 if not ext else ext + 8.0, "by": min(18.0, max(6.0, math.ceil(3 * (height * math.tan(math.radians(MIN_TIP + 0.5)) - reach))))})      # kotak akrilik tidak berkaki, jadi diperdalam
        facts["tip_deg"] = round(tip, 1)

    # ---------------------------------------------- 7. udara
    solid_tris = np.concatenate([m.triangles for m in meshes.values()]).astype(np.float64)
    fan = next((c for c in inside if registry.get(c.cid)["class"] == "dc_fan"), None)
    if fan:
        m = registry.get(fan.cid)["mount"]
        ctr = boxes[f"c:{fan.ref}"].mean(0)
        k = 2600
        i = np.arange(k) + 0.5
        rad = np.sqrt((m["hub"] / 2) ** 2 + (m["bore"] ** 2 / 4 - (m["hub"] / 2) ** 2) * i / k)
        ang = i * 2.399963
        pts = np.stack([ctr[0] + rad * np.cos(ang), np.full(k, ctr[1]), ctr[2] + rad * np.sin(ang)], 1)
        front_y, back_y = float(allb[:, 0].min(0)[1]) - 5, float(allb[:, 1].max(0)[1]) + 5
        fwd = cast(pts, np.tile([0.0, -1.0, 0.0], (k, 1)), solid_tris, ctr[1] - front_y)
        bwd = cast(pts, np.tile([0.0, 1.0, 0.0], (k, 1)), solid_tris, back_y - ctr[1])
        open_f, open_b = float(np.isinf(fwd).mean()), float(np.isinf(bwd).mean())
        ok = min(open_f, open_b) >= MIN_OPEN
        r.add("airflow", "pass" if ok else "fail", "Aliran udara lancar", f"Bukaan depan {num(open_f * 100, 0)}% dan belakang {num(open_b * 100, 0)}% dari lintasan bilah, diukur dengan {k} sinar. Minimal {num(MIN_OPEN * 100, 0)}%.", min(open_f, open_b) * 100, MIN_OPEN * 100, "%",
              fix=None if ok else {"op": "open_grille"})
        others = [mm for c in inside if c is not fan for s in c.solids for mm in [tessellate(s, "#000")]]
        blocked = 0.0
        if others:
            tr = np.concatenate([o.triangles for o in others]).astype(np.float64)
            blocked = float(np.isfinite(cast(pts, np.tile([0.0, 1.0, 0.0], (k, 1)), tr, back_y - ctr[1])).mean())
        r.add("duct", "pass" if blocked < 0.02 else "fail", "Saluran udara bebas komponen", "Tidak ada kabel atau papan di belakang bilah." if blocked < 0.02 else f"{num(blocked * 100, 0)}% saluran tertutup komponen.", fix=None if blocked < 0.02 else {"op": "deeper", "by": 6.0})
        gap = _largest_gap(P)
        r.add("finger", "pass" if gap <= FINGER_GAP else "fail", "Jari tidak bisa masuk gril", f"Celah terbesar {num(gap)} mm, batas {num(FINGER_GAP, 0)} mm.", gap, FINGER_GAP, "mm", fix=None if gap <= FINGER_GAP else {"op": "tighter_grille"})

    # ---------------------------------------------- 8. port, layar, sensor bisa dijangkau dari luar
    blocked_ports, seen = [], 0
    for face, sign, half in (("right", 1.0, b["Wo"] / 2), ("left", -1.0, -b["Wo"] / 2)):
        for f in P[face]:
            if not f.get("port"):
                continue
            seen += 1
            y, z = f["at"]
            pw = 4.2 if f["port"] == "usb_c" else 3.6
            grid = [(y + dy, z + dz) for dy in (-1.2, 0, 1.2) for dz in (-pw, 0, pw)]
            o = np.array([[half - sign * (b["t"] + 0.5), q, w] for q, w in grid])
            if np.isfinite(cast(o, np.tile([sign, 0.0, 0.0], (len(o), 1)), solid_tris, 30)).any():
                blocked_ports.append(f["port"])
    dark = []
    for c in inside:
        m = registry.get(c.cid)["mount"]
        if m["type"] != "window":
            continue
        seen += 1
        loc = c.loc
        out_dir = np.array(tuple((loc * _loc((0, 0, 1))).position)) - np.array(tuple(loc.position))
        for w in m["windows"]:
            if w["shape"] in ("grille", "slots"):
                continue
            hw, hh = (w["d"] / 2 * 0.55, w["d"] / 2 * 0.55) if w["shape"] == "circle" else (w["w"] / 2 * 0.85, w["h"] / 2 * 0.8)
            o = np.array([tuple((loc * _loc((w["u"] + a * hw, w["v"] + e * hh, 0.05))).position) for a in (-1, 0, 1) for e in (-1, 0, 1)])
            if np.isfinite(cast(o, np.tile(out_dir, (len(o), 1)), solid_tris, 40)).any():
                dark.append(c.label)
                break
    bad = [f"port {p.replace('_', '-').upper()}" for p in blocked_ports] + dark
    if seen:
        r.add("access", "fail" if bad else "pass", "Port, layar, dan sensor tidak terhalang", "Terhalang casing: " + ", ".join(bad) if bad else f"{seen} bukaan diuji dengan sinar dari dalam ke luar.", fix={"op": "regenerate"} if bad else None)

    # ---------------------------------------------- 9. sekrup bertemu lubangnya
    if three_d and b["post"]:
        miss = []
        body, cov = parts["body"], parts["cover"]
        from .topologies.box import screw_at
        for sx in (-1, 1):
            for sz in (-1, 1):
                x, z = screw_at(P, sx, sz)
                y_post = b["Do"] - b["tc"] - 5
                hole_ok = not _inside(cov, (x, b["Do"] - b["tc"] / 2, z)) and not _inside(body, (x, y_post, z))
                ring = [_inside(body, (x + 2.4 * math.cos(a), y_post, z + 2.4 * math.sin(a))) for a in np.linspace(0, 2 * math.pi, 8, endpoint=False)]
                if not hole_ok or sum(ring) < 7:
                    miss.append(f"pojok {'kanan' if sx > 0 else 'kiri'} {'atas' if sz > 0 else 'bawah'}")
        bite = 10 - b["tc"]
        r.add("screws", "fail" if miss else "pass", "Sekrup tutup masuk ke tiangnya", "Tidak segaris: " + ", ".join(miss) if miss else f"Empat sekrup M3 × 10 segaris dan menggigit {num(bite)} mm plastik.", fix={"op": "regenerate"} if miss else None)

    order = {"fail": 0, "warn": 1, "info": 2, "pass": 3}
    items = sorted(r.items, key=lambda x: order[x["status"]])
    return {"ok": not any(x["status"] == "fail" for x in items), "checks": items, "facts": facts, "counts": {k: sum(x["status"] == k for x in items) for k in ("pass", "info", "warn", "fail")}}


def _largest_gap(P: dict[str, Any]) -> float:
    """Diameter bola terbesar yang bisa lewat gril: lingkaran dalam terbesar di setiap bukaan."""
    from .topologies.box import grille
    f = next(x for x in P["front"] if x["op"] == "cut" and x["shape"] == "grille")
    opening = grille(f["d"], f.get("hub", 0), P["grille"], f.get("fine", False))
    worst, seen = 0.0, set()
    for face in opening.faces():
        key = (round(face.area, 1), round(sum(e.length for e in face.edges()), 1))
        if key in seen:                                       # bukaan yang bentuknya sama cukup diukur sekali
            continue
        seen.add(key)
        rim = np.array([tuple(e @ u)[:2] for e in face.outer_wire().order_edges() for u in np.linspace(0, 1, 24, endpoint=False)])
        lo, hi = rim.min(0), rim.max(0)
        gx, gy = np.meshgrid(np.linspace(lo[0], hi[0], 46), np.linspace(lo[1], hi[1], 46))
        q = np.stack([gx.ravel(), gy.ravel()], 1)
        a, b = rim, np.roll(rim, -1, 0)
        cross = ((a[:, 1] > q[:, 1, None]) != (b[:, 1] > q[:, 1, None])) & (q[:, 0, None] < (b[:, 0] - a[:, 0]) * (q[:, 1, None] - a[:, 1]) / np.where(a[:, 1] == b[:, 1], 1e-9, b[:, 1] - a[:, 1]) + a[:, 0])
        q = q[cross.sum(1) % 2 == 1]
        if len(q):
            worst = max(worst, 2 * float(np.sqrt(((q[:, None] - rim[None]) ** 2).sum(-1)).min(1).max()))
    return worst


def _inside(part, p) -> bool:
    return any(s.is_inside(Vector(*p), 1e-4) for s in part.solids())


def _axis(k: str):
    from build123d import Axis
    return Axis.X if k == "x" else Axis.Y


def _loc(p):
    from build123d import Location
    return Location(p)
