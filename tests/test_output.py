"""Keluaran untuk manusia: program mikrokontroler, panduan rakit, daftar belanja, dan diagram."""

from __future__ import annotations

import csv
import io
import re
import shutil
import subprocess
from pathlib import Path

import pytest
from data_ideas import BARU, LAMA

from protomaker.circuit import diagram
from protomaker.circuit.graph import from_dict
from protomaker.output import bom
from protomaker.output.firmware import sketch
from protomaker.output.guide import safety
from protomaker.plan.planner import plan
from protomaker.spec.parser import apply_answers, parse

STUBS = Path(__file__).parent / "fixtures" / "arduino"


def ready(idea):
    r = parse(idea)
    s = apply_answers(r["spec"], {}, r["questions"])
    p = plan(s)
    return s, p, from_dict(p["circuit"])


@pytest.fixture(scope="module")
def sketches():
    out = {}
    for case in LAMA + BARU:
        s, _, c = ready(case[0])
        f = sketch(s, c)
        if f:
            out.setdefault(f["code"], (case[0], c, f))
    return list(out.values())


@pytest.mark.skipif(not shutil.which("g++"), reason="butuh g++")
def test_semua_program_lolos_kompilator(sketches, tmp_path) -> None:
    assert len(sketches) >= 25
    bad = []
    for idea, _, f in sketches:
        src = tmp_path / "a.cpp"
        src.write_text("#include <Arduino.h>\n" + f["code"], encoding="utf-8")
        r = subprocess.run(["g++", "-std=c++17", "-fsyntax-only", "-Wall", "-Werror", f"-I{STUBS}", str(src)], capture_output=True, text=True)
        if r.returncode:
            bad.append((idea, r.stderr[:400]))
    assert not bad, bad


def test_pin_di_program_sama_dengan_rangkaian(sketches) -> None:
    for idea, c, f in sketches:
        for m in c.pin_map:
            pins = re.findall(r"\b(?:GPIO|D|A)(\d+)", m["pin"])
            assert pins, m
            if m["pin"].startswith("A") or "SDA" in m["pin"] and "Wire.begin();" in f["code"]:
                continue                                      # pin analog Nano memakai nama A0, dan I2C Nano sudah tetap
            assert all(re.search(rf"\b{n}\b", f["code"]) for n in pins), (idea, m)


def test_peringatan_keselamatan_sesuai_isi() -> None:
    s, _, c = ready(LAMA[0][0])
    text = " ".join(x["title"] + x["detail"] for x in safety(s, c))
    assert "18650" in text and "B−" in text and "220" not in text
    s, _, c = ready("alarm kebocoran gas LPG untuk dapur, bunyi keras")
    ids = {n.component_id for n in c.nodes.values()}
    text = " ".join(x["detail"] for x in safety(s, c))
    assert "sensor-mq2" in ids and "bersertifikat" in text and "18650" not in text


def test_csv_belanja_bisa_dibuka_excel_dan_aman() -> None:
    s, p, _ = ready(LAMA[0][0])
    lines = [dict(ln) for ln in p["lines"]]
    b = bom.build(lines, s, {ln["component_id"]: ln["slots"][0] for ln in lines})
    text = bom.to_csv(b)
    assert text.startswith("\ufeff"), "Excel butuh BOM supaya huruf dan tanda dibaca benar"
    rows = list(csv.reader(io.StringIO(text.lstrip("\ufeff")), delimiter=";"))
    assert len(rows) > len(b["rows"]) and all(not cell.startswith(("=", "+", "@")) for r in rows for cell in r), "sel tidak boleh dibaca sebagai rumus"
    assert sum(r["cost"] for r in b["rows"]) + b["shipping"] == b["total"]


def test_diagram_aman_dari_nama_aneh() -> None:
    _, _, c = ready(LAMA[2][0])
    next(iter(c.nodes.values())).label = '<script>alert("x")</script>'
    svg = diagram.to_svg(diagram.build(c))
    assert "<script" not in svg
    import xml.etree.ElementTree as ET
    ET.fromstring(svg)
