"""Membaca ide, menanyakan yang belum jelas, dan menerapkan jawaban."""

from __future__ import annotations

import pytest
from data_ideas import BARU, LAMA
from pydantic import ValidationError

from protomaker.spec.parser import apply_answers, parse, parse_money
from protomaker.spec.schema import Spec


def faults(idea, need, never, sources, more) -> list[str]:
    s: Spec = parse(idea)["spec"]
    kinds = {f.kind for f in s.functions}
    out = []
    if not need <= kinds:
        out.append(f"kurang {need - kinds}")
    if never & kinds:
        out.append(f"kelebihan {never & kinds}")
    if not sources <= set(s.sources):
        out.append(f"sumber {s.sources}, seharusnya ada {sources}")
    for k, v in more.items():
        got = (s.max_dims.w if s.max_dims else None) if k == "max" else s.fn("airflow").params.get("size_mm") if k == "fan" else len(s.unsupported) if k == "unsupported" else getattr(s, k)
        if got != v:
            out.append(f"{k}={got}, seharusnya {v}")
    return out


@pytest.mark.parametrize("case", LAMA + BARU, ids=lambda c: c[0][:44])
def test_ide_terbaca(case) -> None:
    assert not faults(*case)


def test_hanya_menanyakan_yang_belum_disebut() -> None:
    asked = {q["id"] for q in parse(LAMA[0][0])["questions"]}
    assert not asked & {"size", "runtime", "fabrication"}, "sudah disebut di idenya"
    vague = parse("kipas portabel pakai baterai")["questions"]
    assert 1 <= len(vague) <= 3 and {"size", "runtime"} <= {q["id"] for q in vague}


def test_jawaban_dipakai_dan_yang_kosong_dicatat() -> None:
    r = parse("kipas portabel pakai baterai")
    s = apply_answers(r["spec"], {"size": "120", "runtime": ""}, r["questions"])
    assert s.max_dims.w == 120 and s.fn("airflow").params["size_mm"] == 80, "casing 12 cm tidak muat kipas 120 mm"
    assert s.runtime_h == 5 and any("Dijawab otomatis" in a for a in s.assumptions)


@pytest.mark.parametrize("idea,default", [
    ("penyiram tanaman otomatis sensor kelembapan tanah, panel surya", "24"), ("alarm gerak baterai isi ulang", "24"), ("pantau suhu gudang dari hp, baterai", "24"),
    ("kipas portabel pakai baterai", "5"), ("lampu taman tenaga surya yang otomatis nyala malam", "5"), ("pengukur jarak ultrasonik genggam ada layarnya, baterai", "5"),
])
def test_alat_pemantau_dirancang_menyala_terus(idea, default) -> None:
    q = next(q for q in parse(idea)["questions"] if q["id"] == "runtime")
    assert q["default"] == default


@pytest.mark.parametrize("text,value", [("budget 300 ribu", 300000), ("rp 250.000", 250000), ("maks 1,5 juta", 1500000), ("150rb", 150000), ("300k", 300000), ("5 jam", None), ("22 cm", None), ("rp 500", None)])
def test_uang(text, value) -> None:
    assert parse_money(" " + text + " ") == value


@pytest.mark.parametrize("idea", ["", "kipas", "       "])
def test_ide_terlalu_pendek(idea) -> None:
    with pytest.raises(ValueError):
        parse(idea)


def test_ide_yang_tidak_dikenali_tidak_mengarang() -> None:
    r = parse("meja lipat kayu jati untuk ruang tamu")
    assert not r["spec"].functions


def test_batas_nilai_dijaga_skema() -> None:
    base = parse(LAMA[0][0])["spec"].model_dump()
    for bad in ({"budget": -5}, {"runtime_h": 9999}, {"body_color": "merah"}, {"fabrication": "cor"}, {"max_dims": {"w": 5, "h": 5, "d": 5}}, {"name": "x"}):
        with pytest.raises(ValidationError):
            Spec(**{**base, **bad})
