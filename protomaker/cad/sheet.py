"""Lembar gambar: sekumpulan garis dan teks dalam mm, bisa ditulis ke SVG, PDF, dan DXF.

Koordinat lembar: asal di kiri bawah, sumbu Y ke atas (seperti PDF dan DXF).
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from html import escape
from pathlib import Path

# gaya -> (tebal garis mm, pola putus mm, warna)
STYLES = {
    "outline": (0.40, None, "#15181b"), "thin": (0.18, None, "#15181b"), "hidden": (0.18, (1.6, 1.0), "#8b9197"), "center": (0.13, (5.0, 1.2, 1.0, 1.2), "#8a5a3c"),
    "dim": (0.13, None, "#1f5fa8"), "frame": (0.50, None, "#15181b"), "grid": (0.18, None, "#15181b"), "cut": (0.10, None, "#d0202a"), "engrave": (0.10, None, "#1f5fa8"),
    "fill": (0.0, None, "#1f5fa8"), "leader": (0.13, None, "#15181b"),
}
LAYER = {"outline": "GARIS_TAMPAK", "thin": "GARIS_TIPIS", "hidden": "GARIS_SEMBUNYI", "center": "SUMBU", "dim": "UKURAN", "fill": "UKURAN", "frame": "BINGKAI", "grid": "BINGKAI",
         "cut": "POTONG", "engrave": "GORES", "leader": "UKURAN"}
DXF_COLOR = {"GARIS_TAMPAK": 7, "GARIS_TIPIS": 8, "GARIS_SEMBUNYI": 9, "SUMBU": 34, "UKURAN": 5, "BINGKAI": 7, "POTONG": 1, "GORES": 5, "TEKS": 7}


@dataclass
class Sheet:
    w: float
    h: float
    title: str = ""
    lines: list[tuple[str, list[tuple[float, float]], bool]] = field(default_factory=list)            # gaya, titik, tertutup
    arcs: list[tuple[str, float, float, float, float, float]] = field(default_factory=list)            # gaya, cx, cy, r, sudut awal, sudut akhir
    texts: list[tuple[float, float, str, float, str, float, bool, str]] = field(default_factory=list)  # x, y, isi, tinggi, rata, putar, tebal, warna
    solids: list[tuple[list[tuple[float, float]], str]] = field(default_factory=list)
    badges: list[tuple[float, float, float, str]] = field(default_factory=list)                        # balon nomor: x, y, r, isi

    # ------------------------------------------------------------ gambar dasar
    def line(self, x0, y0, x1, y1, style="outline"):
        self.lines.append((style, [(x0, y0), (x1, y1)], False))

    def poly(self, pts, style="outline", closed=False):
        if len(pts) > 1:
            self.lines.append((style, [(float(x), float(y)) for x, y in pts], closed))

    def rect(self, x, y, w, h, style="outline"):
        self.poly([(x, y), (x + w, y), (x + w, y + h), (x, y + h)], style, True)

    def circle(self, x, y, r, style="outline"):
        self.arcs.append((style, x, y, r, 0.0, 360.0))

    def arc(self, x, y, r, a0, a1, style="outline"):
        self.arcs.append((style, x, y, r, a0, a1))

    def text(self, x, y, s, size=2.5, align="left", rot=0.0, bold=False, color="#15181b"):
        self.texts.append((x, y, str(s), size, align, rot, bold, color))

    def fill(self, pts, color="#1f5fa8"):
        self.solids.append(([(float(x), float(y)) for x, y in pts], color))

    def arrow(self, x, y, angle, size=2.2, color="#1f5fa8"):
        """Ujung panah di (x,y) menunjuk ke arah `angle` (derajat)."""
        a = math.radians(angle)
        c, s = math.cos(a), math.sin(a)
        back, half = -size, size * 0.17
        self.fill([(x, y), (x + back * c - half * -s, y + back * s - half * c), (x + back * c + half * -s, y + back * s + half * c)], color)

    # ------------------------------------------------------------ ukuran
    def dim(self, x0, y0, x1, y1, offset, label, axis="h", size=2.5):
        """Ukuran linear. `axis` h: jarak mendatar, garis ukur di y=offset. v: jarak tegak, garis ukur di x=offset."""
        if axis == "h":
            if x1 < x0:
                x0, y0, x1, y1 = x1, y1, x0, y0
            up = 1 if offset > max(y0, y1) else -1
            for x, y in ((x0, y0), (x1, y1)):
                self.line(x, y + up * 0.8, x, offset + up * 1.2, "dim")
            wide = x1 - x0
            tw = text_width(label, size)
            if wide > tw + 6:
                self.line(x0, offset, x1, offset, "dim")
                self.arrow(x0, offset, 180), self.arrow(x1, offset, 0)
                self.text((x0 + x1) / 2, offset + 0.8, label, size, "center", color="#1f5fa8")
            else:                                             # sempit: panah dari luar, angka di samping
                self.line(x0 - 5, offset, x1 + 5 + tw + 1, offset, "dim")
                self.arrow(x0, offset, 0), self.arrow(x1, offset, 180)
                self.text(x1 + 5.5, offset + 0.8, label, size, "left", color="#1f5fa8")
        else:
            if y1 < y0:
                x0, y0, x1, y1 = x1, y1, x0, y0
            out = 1 if offset > max(x0, x1) else -1
            for x, y in ((x0, y0), (x1, y1)):
                self.line(x + out * 0.8, y, offset + out * 1.2, y, "dim")
            tall = y1 - y0
            tw = text_width(label, size)
            if tall > tw + 6:
                self.line(offset, y0, offset, y1, "dim")
                self.arrow(offset, y0, 270), self.arrow(offset, y1, 90)
                self.text(offset - 0.8, (y0 + y1) / 2, label, size, "center", 90, color="#1f5fa8")
            else:
                self.line(offset, y0 - 5, offset, y1 + 5 + tw + 1, "dim")
                self.arrow(offset, y0, 90), self.arrow(offset, y1, 270)
                self.text(offset - 0.8, y1 + 5.5 + tw / 2, label, size, "center", 90, color="#1f5fa8")

    def leader(self, x, y, tx, ty, label, size=2.5, align=None):
        """Garis penunjuk dari titik (x,y) ke teks di (tx,ty)."""
        side = 1 if tx >= x else -1
        self.line(x, y, tx, ty, "dim")
        ang = math.degrees(math.atan2(y - ty, x - tx))
        self.arrow(x, y, ang)
        rows = label.split("\n")
        width = max(text_width(r, size) for r in rows)
        self.line(tx, ty, tx + side * (width + 1.5), ty, "dim")
        for i, r in enumerate(rows):
            self.text(tx + side * 0.8, ty + 0.8 - i * (size + 1.0) - (0.2 if i else 0), r, size, "left" if side > 0 else "right", color="#1f5fa8")

    # ------------------------------------------------------------ keluaran
    def svg(self, standalone: bool = True) -> str:
        f = lambda v: f"{v:.3f}".rstrip("0").rstrip(".") or "0"      # noqa: E731
        Y = lambda y: self.h - y                                      # noqa: E731
        out = [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {f(self.w)} {f(self.h)}"' + (f' width="{f(self.w)}mm" height="{f(self.h)}mm"' if standalone else "") + f' role="img" aria-label="{escape(self.title)}">',
               f'<rect width="{f(self.w)}" height="{f(self.h)}" fill="#fff"/>']
        groups: dict[str, list[str]] = {}
        for st, pts, closed in self.lines:
            groups.setdefault(st, []).append("M" + "L".join(f"{f(x)} {f(Y(y))}" for x, y in pts) + ("Z" if closed else ""))
        for st, cx, cy, r, a0, a1 in self.arcs:
            if a1 - a0 >= 359.99:
                d = f"M{f(cx - r)} {f(Y(cy))}a{f(r)} {f(r)} 0 1 0 {f(2 * r)} 0a{f(r)} {f(r)} 0 1 0 {f(-2 * r)} 0Z"
            else:
                p0 = (cx + r * math.cos(math.radians(a0)), cy + r * math.sin(math.radians(a0)))
                p1 = (cx + r * math.cos(math.radians(a1)), cy + r * math.sin(math.radians(a1)))
                d = f"M{f(p0[0])} {f(Y(p0[1]))}A{f(r)} {f(r)} 0 {1 if (a1 - a0) % 360 > 180 else 0} 0 {f(p1[0])} {f(Y(p1[1]))}"
            groups.setdefault(st, []).append(d)
        for st in ("grid", "frame", "hidden", "center", "thin", "outline", "engrave", "cut", "leader", "dim"):
            if st in groups:
                lw, dash, color = STYLES[st]
                out.append(f'<path d="{"".join(groups[st])}" fill="none" stroke="{color}" stroke-width="{lw}" stroke-linecap="round" stroke-linejoin="round"' + (f' stroke-dasharray="{" ".join(map(str, dash))}"' if dash else "") + "/>")
        for pts, color in self.solids:
            out.append(f'<path d="M{"L".join(f"{f(x)} {f(Y(y))}" for x, y in pts)}Z" fill="{color}"/>')
        for x, y, r, _tag in self.badges:
            out.append(f'<circle cx="{f(x)}" cy="{f(Y(y))}" r="{f(r)}" fill="#fff" stroke="#15181b" stroke-width=".2"/>')
        out.append('<g font-family="Helvetica,Arial,sans-serif">')
        for x, y, _r, tag in self.badges:
            size = 2.0 if len(tag) > 2 else 2.3
            out.append(f'<text x="{f(x)}" y="{f(Y(y - size * 0.43))}" font-size="{f(size * 1.38)}" text-anchor="middle" fill="#15181b">{escape(tag)}</text>')
        for x, y, s, size, align, rot, bold, color in self.texts:
            anchor = {"left": "start", "center": "middle", "right": "end"}[align]
            turn = f' transform="rotate({f(-rot)} {f(x)} {f(Y(y))})"' if rot else ""
            out.append(f'<text x="{f(x)}" y="{f(Y(y))}" font-size="{f(size * 1.38)}" text-anchor="{anchor}" fill="{color}"' + (' font-weight="700"' if bold else "") + f"{turn}>{escape(s)}</text>")
        out.append("</g></svg>")
        return "".join(out)

    def draw_pdf(self, c) -> None:
        """Gambar ke kanvas reportlab yang satuannya sudah diskalakan ke mm."""
        from reportlab.lib.colors import HexColor
        c.setLineCap(1), c.setLineJoin(1)
        for st, pts, closed in self.lines:
            lw, dash, color = STYLES[st]
            c.setLineWidth(lw), c.setStrokeColor(HexColor(color)), c.setDash(list(dash) if dash else [])
            p = c.beginPath()
            p.moveTo(*pts[0])
            for q in pts[1:]:
                p.lineTo(*q)
            if closed:
                p.close()
            c.drawPath(p)
        for st, cx, cy, r, a0, a1 in self.arcs:
            lw, dash, color = STYLES[st]
            c.setLineWidth(lw), c.setStrokeColor(HexColor(color)), c.setDash(list(dash) if dash else [])
            c.circle(cx, cy, r) if a1 - a0 >= 359.99 else c.arc(cx - r, cy - r, cx + r, cy + r, a0, (a1 - a0) % 360)
        c.setDash([])
        for pts, color in self.solids:
            c.setFillColor(HexColor(color))
            p = c.beginPath()
            p.moveTo(*pts[0])
            for q in pts[1:]:
                p.lineTo(*q)
            p.close()
            c.drawPath(p, stroke=0, fill=1)
        for x, y, r, tag in self.badges:
            size = 2.0 if len(tag) > 2 else 2.3
            c.setLineWidth(0.2), c.setStrokeColor(HexColor("#15181b")), c.setFillColor(HexColor("#ffffff"))
            c.circle(x, y, r, stroke=1, fill=1)
            c.setFillColor(HexColor("#15181b")), c.setFont("Helvetica", size * 1.38)
            c.drawCentredString(x, y - size * 0.43, tag)
        for x, y, s, size, align, rot, bold, color in self.texts:
            c.saveState()
            c.setFillColor(HexColor(color)), c.setFont("Helvetica-Bold" if bold else "Helvetica", size * 1.38)
            c.translate(x, y), c.rotate(rot)
            {"left": c.drawString, "center": c.drawCentredString, "right": c.drawRightString}[align](0, 0, s)
            c.restoreState()

    def draw_dxf(self, msp, dx: float = 0.0, dy: float = 0.0, scale: float = 1.0) -> None:
        from ezdxf.enums import TextEntityAlignment as A
        T = lambda x, y: ((x + dx) * scale, (y + dy) * scale)            # noqa: E731
        for st, pts, closed in self.lines:
            msp.add_lwpolyline([T(*p) for p in pts], close=closed, dxfattribs={"layer": LAYER[st]})
        for st, cx, cy, r, a0, a1 in self.arcs:
            if a1 - a0 >= 359.99:
                msp.add_circle(T(cx, cy), r * scale, dxfattribs={"layer": LAYER[st]})
            else:
                msp.add_arc(T(cx, cy), r * scale, a0, a1, dxfattribs={"layer": LAYER[st]})
        for pts, _ in self.solids:
            q = [T(*p) for p in pts[:3]]
            msp.add_solid([q[0], q[1], q[2], q[2]], dxfattribs={"layer": "UKURAN"})
        for x, y, r, tag in self.badges:
            msp.add_circle(T(x, y), r * scale, dxfattribs={"layer": "UKURAN"})
            msp.add_text(tag, height=2.2 * scale, dxfattribs={"layer": "UKURAN"}).set_placement(T(x, y), align=A.MIDDLE_CENTER)
        for x, y, s, size, align, rot, _b, color in self.texts:
            t = msp.add_text(s, height=size * scale, rotation=rot, dxfattribs={"layer": "UKURAN" if color == "#1f5fa8" else "TEKS"})
            t.set_placement(T(x, y), align={"left": A.LEFT, "center": A.CENTER, "right": A.RIGHT}[align])


def text_width(s: str, size: float, bold: bool = False) -> float:
    """Lebar teks Helvetica dalam mm untuk tinggi huruf kapital `size`."""
    from reportlab.pdfbase.pdfmetrics import stringWidth
    return stringWidth(s, "Helvetica-Bold" if bold else "Helvetica", size * 1.38)


def write_pdf(path: Path, sheets: list[Sheet], title: str) -> None:
    from reportlab.pdfgen.canvas import Canvas
    k = 72 / 25.4
    path.parent.mkdir(parents=True, exist_ok=True)
    c = Canvas(str(path), pagesize=(sheets[0].w * k, sheets[0].h * k))
    c.setTitle(title), c.setCreator("Proto Maker")
    for s in sheets:
        c.setPageSize((s.w * k, s.h * k))
        c.saveState()
        c.scale(k, k)
        s.draw_pdf(c)
        c.restoreState()
        c.showPage()
    c.save()


def new_dxf():
    import ezdxf
    from ezdxf import units
    doc = ezdxf.new("R2010", setup=True)
    doc.units = units.MM
    for name, color in DXF_COLOR.items():
        doc.layers.add(name, color=color)
    doc.layers.get("GARIS_SEMBUNYI").dxf.linetype = "DASHED"
    doc.layers.get("SUMBU").dxf.linetype = "CENTER"
    return doc


def write_dxf(path: Path, sheets: list[Sheet], scales: list[float] | None = None) -> None:
    """Lembar berjajar ke kanan. `scales` mengembalikan gambar ke skala 1:1 supaya bisa diukur di CAD."""
    doc = new_dxf()
    msp = doc.modelspace()
    x = 0.0
    for i, s in enumerate(sheets):
        k = (scales or [1.0] * len(sheets))[i]
        s.draw_dxf(msp, dx=x / k, scale=k)
        x += s.w * k + 30
    path.parent.mkdir(parents=True, exist_ok=True)
    doc.saveas(path)
