"""Panduan rakit dalam satu PDF: ringkasan, diagram kabel, daftar kabel, langkah bergambar, dan catatan keselamatan."""

from __future__ import annotations

from pathlib import Path
from typing import Any
from xml.sax.saxutils import escape

from reportlab.lib.colors import HexColor
from reportlab.lib.enums import TA_RIGHT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.platypus import BaseDocTemplate, Flowable, Frame, Image, KeepTogether, PageBreak, PageTemplate, Paragraph, Spacer, Table, TableStyle

INK, MUTE, LINE, WARN = HexColor("#15181b"), HexColor("#5b6167"), HexColor("#d5d8d6"), HexColor("#9a3412")
BODY = ParagraphStyle("b", fontName="Helvetica", fontSize=10, leading=14.5, textColor=INK)
SMALL = ParagraphStyle("s", parent=BODY, fontSize=8.5, leading=11.5)
MUTED = ParagraphStyle("m", parent=SMALL, textColor=MUTE)
H1 = ParagraphStyle("h1", parent=BODY, fontName="Helvetica-Bold", fontSize=20, leading=25, spaceAfter=4)
H2 = ParagraphStyle("h2", parent=BODY, fontName="Helvetica-Bold", fontSize=13.5, leading=18, spaceBefore=10, spaceAfter=5)
H3 = ParagraphStyle("h3", parent=BODY, fontName="Helvetica-Bold", fontSize=11, leading=15, spaceAfter=2)
RIGHT = ParagraphStyle("r", parent=SMALL, alignment=TA_RIGHT)


def rupiah(v: float) -> str:
    return "Rp" + f"{round(v):,}".replace(",", ".")


class Diagram(Flowable):
    """Diagram kabel digambar ulang sebagai vektor PDF."""

    def __init__(self, d: dict[str, Any], width: float) -> None:
        super().__init__()
        self.d, self.k = d, min(width / d["w"], 3.0)
        self.width, self.height = d["w"] * self.k, d["h"] * self.k

    def wrap(self, *_a):
        return self.width, self.height

    def draw(self) -> None:
        c, d = self.canv, self.d
        c.saveState()
        c.scale(self.k, self.k)
        Y = lambda y: d["h"] - y          # noqa: E731
        c.setLineCap(1), c.setLineJoin(1), c.setLineWidth(0.6)
        for q in d["wires"]:
            c.setStrokeColor(HexColor(d["nets"][q["net"]]["color"]))
            p = c.beginPath()
            p.moveTo(q["pts"][0][0], Y(q["pts"][0][1]))
            for x, y in q["pts"][1:]:
                p.lineTo(x, Y(y))
            c.drawPath(p)
        for q in d["dots"]:
            c.setFillColor(HexColor(d["nets"][q["net"]]["color"]))
            c.circle(q["x"], Y(q["y"]), 0.9, stroke=0, fill=1)
        for t in d["tags"]:
            c.setFillColor(HexColor(d["nets"][t["net"]]["color"])), c.setFont("Helvetica-Bold", 2.9)
            (c.drawString if t["dir"] > 0 else c.drawRightString)(t["x"] + t["dir"], Y(t["y"] + 0.9), t["text"])
        from ..circuit.diagram import _cut, short_pin
        for b in d["blocks"]:
            c.setFillColor(HexColor("#ffffff")), c.setStrokeColor(INK), c.setLineWidth(0.3)
            c.roundRect(b["x"], Y(b["y"] + b["h"]), b["w"], b["h"], 1.3, stroke=1, fill=1)
            c.setFillColor(INK), c.setFont("Helvetica-Bold", 3.2)
            c.drawCentredString(b["x"] + b["w"] / 2, Y(b["y"] + 4.6), _cut(b["label"], 22))
            c.setFillColor(MUTE), c.setFont("Helvetica", 2.8)
            c.drawCentredString(b["x"] + b["w"] / 2, Y(b["y"] + 8.5), _cut(b["ref"] + ", " + (b["note"] or b["name"]), 25))
            c.setFillColor(INK), c.setFont("Helvetica", 2.9)
            for p in b["pins"]:
                (c.drawRightString if p["dir"] > 0 else c.drawString)(p["x"] - p["dir"] * 1.6, Y(p["y"] + 0.9), short_pin(p["name"]).replace("−", "-"))
        c.restoreState()


def _clean(s: str) -> str:
    return escape(str(s)).replace("−", "-").replace("Ω", " ohm")


def _p(s: str, style=BODY) -> Paragraph:
    return Paragraph(_clean(s), style)


def _table(rows: list[list[Any]], widths: list[float]) -> Table:
    t = Table(rows, colWidths=widths, repeatRows=1, hAlign="LEFT")
    t.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP"), ("LINEBELOW", (0, 0), (-1, 0), 0.7, INK), ("LINEBELOW", (0, 1), (-1, -1), 0.4, LINE), ("LEFTPADDING", (0, 0), (-1, -1), 0), ("RIGHTPADDING", (0, 0), (-1, -1), 6),
                           ("TOPPADDING", (0, 0), (-1, -1), 3), ("BOTTOMPADDING", (0, 0), (-1, -1), 4)]))
    return t


def write(path: Path, folder: Path, name: str, version: str, summary: str, bom: dict[str, Any], guide: dict[str, Any], wires: list[dict[str, Any]], diagram: dict[str, Any], facts: list[tuple[str, str]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    W = A4[0] - 40 * mm

    def footer(c, doc):
        c.saveState()
        c.setFont("Helvetica", 8), c.setFillColor(MUTE)
        c.drawString(20 * mm, 11 * mm, f"{name}, {version}".replace("−", "-"))
        c.drawRightString(A4[0] - 20 * mm, 11 * mm, str(doc.page))
        c.restoreState()

    doc = BaseDocTemplate(str(path), pagesize=A4, leftMargin=20 * mm, rightMargin=20 * mm, topMargin=18 * mm, bottomMargin=20 * mm, title=f"Panduan rakit {name}", author="Proto Maker")
    doc.addPageTemplates([PageTemplate(id="p", frames=[Frame(20 * mm, 20 * mm, W, A4[1] - 38 * mm, id="f", leftPadding=0, rightPadding=0, topPadding=0, bottomPadding=0)], onPage=footer)])
    out: list[Any] = [_p(f"Panduan rakit {name}", H1), _p(summary, MUTED), Spacer(1, 6)]
    if (folder / "gambar" / "exploded.png").exists():
        out.append(Image(str(folder / "gambar" / "exploded.png"), width=W, height=W * 760 / 1200))
    out += [Spacer(1, 6), _table([[_p("Fakta", SMALL), _p("Nilai", SMALL)]] + [[_p(a, SMALL), _p(b, SMALL)] for a, b in facts], [W * 0.4, W * 0.6])]
    out += [PageBreak(), _p("Baca dulu", H2)]
    for s in guide["safety"]:
        out.append(KeepTogether([_p(s["title"], H3), _p(s["detail"]), Spacer(1, 5)]))
    out += [_p("Alat yang dibutuhkan", H2), _p(", ".join([guide["tools"][0], *[t[0].lower() + t[1:] for t in guide["tools"][1:]]]) + ".")]
    out += [PageBreak(), _p("Komponen dan bahan", H2)]
    rows = [[_p("Komponen", SMALL), _p("Jumlah", SMALL), _p("Beli di", SMALL), _p("Harga", RIGHT)]]
    for r in bom["rows"]:
        x = r["listing"]
        shop = f'<link href="{escape(x["buy_url"], {chr(34): "&quot;"})}" color="#1f5fa8">{_clean(x["shop"] or x["marketplace_name"])}</link>, {x["marketplace_name"]}' if x else ("Sudah punya" if r["owned"] else "Perkiraan harga")
        rows.append([_p(r["name"], SMALL), _p(r["qty_text"], SMALL), Paragraph(shop, SMALL), _p(rupiah(r["cost"]), RIGHT)])
    rows.append([_p("Ongkir perkiraan", SMALL), _p(f"{len(bom['stores'])} toko", SMALL), _p("", SMALL), _p(rupiah(bom["shipping"]), RIGHT)])
    rows.append([_p("Total", H3), "", "", Paragraph(f"<b>{rupiah(bom['total'])}</b>", RIGHT)])
    out.append(_table(rows, [W * 0.46, W * 0.12, W * 0.26, W * 0.16]))
    out += [PageBreak(), _p("Diagram pengkabelan", H2), Diagram(diagram, W), Spacer(1, 8), _p("Daftar kabel", H2)]
    rows = [[_p(h, SMALL) for h in ("No", "Dari", "Ke", "Warna", "Ukuran", "Panjang")]]
    for w in wires:
        rows.append([_p(w["id"], SMALL), _p(f"{w['from_label']} {w['from'][1]}", SMALL), _p(f"{w['to_label']} {w['to'][1]}", SMALL), _p(w["color_name"], SMALL), _p("bawaan" if w["built_in"] else f"AWG {w['awg']}", SMALL), _p(f"{w['length_mm']} mm" if w["length_mm"] else "-", SMALL)])
    out.append(_table(rows, [W * 0.08, W * 0.29, W * 0.29, W * 0.11, W * 0.11, W * 0.12]))
    out.append(PageBreak())
    phase = None
    for i, s in enumerate(guide["steps"], 1):
        block: list[Any] = []
        if s["phase"] != phase:
            phase = s["phase"]
            block.append(_p(phase, H2))
        block.append(_p(f"{i}. {s['title']}", H3))
        block += [_p(b) for b in s["body"]]
        for w in s["warn"]:
            block.append(Paragraph(f"<b>Perhatian.</b> {_clean(w)}", ParagraphStyle("w", parent=BODY, textColor=WARN)))
        if s["checks"]:
            block += [Spacer(1, 3), _table([[_p("Yang diperiksa", SMALL), _p("Hasil yang benar", SMALL)]] + [[_p(c["point"], SMALL), _p(c["expect"], SMALL)] for c in s["checks"]], [W * 0.62, W * 0.38])]
        if s["wires"]:
            block.append(_p("Kabel " + ", ".join(s["wires"]) + " di daftar kabel.", MUTED))
        if s["image"]:
            block.append(Spacer(1, 6))
            block.append(Image(str(folder / s["image"]["src"]), width=W * 0.72, height=W * 0.72 * 640 / 960))
        block.append(Spacer(1, 10))
        out.append(KeepTogether(block))
    doc.build(out)
