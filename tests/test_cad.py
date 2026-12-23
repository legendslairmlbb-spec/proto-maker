"""Mesin CAD: desain kipas lolos, geometri yang sengaja dirusak ketahuan, berkas keluarannya bisa dipakai."""

from __future__ import annotations

import copy
import math
import re
from dataclasses import replace
from types import SimpleNamespace

import pytest
from build123d import Align, Box, Compound, Cylinder, Part, Pos, Rotation, import_step
from data_ideas import BARU, LAMA

from protomaker.cad import export, sandbox
from protomaker.cad.assembly import pieces
from protomaker.cad.drawing import Sheet, drawings, fit_table
from protomaker.cad.engine import DesignError, design, standard_code, topology
from protomaker.cad.verify import verify
from protomaker.plan.planner import plan
from protomaker.registry import measures, registry, size_text
from protomaker.spec.parser import apply_answers, parse


def make(idea: str, **more):
    r = parse(idea)
    s = apply_answers(r["spec"], {}, r["questions"])
    for k, v in more.items():
        setattr(s, k, v)
    return design(s, plan(s), replan=lambda avoid=None, cells=None: plan(s, avoid=avoid or set(), cells=cells))


@pytest.fixture(scope="module")
def fan():
    return make(LAMA[0][0])


@pytest.fixture(scope="module")
def laser():
    return make(LAMA[1][0])


def again(d, parts=None, placed=None, P=None, rules=None, spec=None) -> set[str]:
    v = verify(spec or d.spec, P or d.P, parts or d.parts, placed or d.placed, rules or d.rules, topology(d.rules["method"]).PRINT_ROTATION)
    return {c["id"] for c in v["checks"] if c["status"] == "fail"}


# ------------------------------------------------------------------ desain yang benar
def test_kipas_lolos_semua_pemeriksaan(fan) -> None:
    v = fan.verdict
    assert v["ok"] and v["counts"]["fail"] == 0, v["checks"]
    w, h, d = v["facts"]["size"]
    assert max(w, h, d) <= 220 and v["facts"]["tip_deg"] >= 10
    assert set(fan.parts) == {"body", "cover"}
    assert {c.ref for c in fan.placed} == set(fan.circuit.nodes) - {n.ref for n in fan.circuit.nodes.values() if n.slot in ("diode", "pullup", "divider", "flyback")}


def test_laser_lolos_dan_panelnya_mengisi_cangkang(laser) -> None:
    assert laser.verdict["ok"], laser.verdict["checks"]
    parts = list(laser.parts.values())
    whole = parts[0]
    for p in parts[1:]:
        whole = whole + p
    total = sum(p.volume for p in parts)
    assert abs(Compound(whole.solids()).volume - total) < 1.0, "panel tidak boleh berebut ruang di sambungan jari"
    assert len(whole.solids()) == 1, "semua panel harus saling bertemu"


@pytest.mark.parametrize("how", ["3d_print", "laser_cut"])
def test_layar_lcd_terjepit_di_balik_panel(how) -> None:
    d = make("Pemantau ketinggian air tandon pakai sensor ultrasonik, layar LCD, WiFi, adaptor 12V", fabrication=how)
    assert d.verdict["ok"], d.verdict["checks"]
    lcd = registry.get("display-lcd1602")
    window = next(f for f in d.P["front"] if f["for"].startswith("DS") and f.get("shape") == "rect")
    bezel = next(s["size"] for s in lcd["shape"] if s["at"][2] == -lcd["mount"]["gap"])
    assert 66 <= window["w"] < bezel[0] and 16 <= window["h"] < bezel[1], "jendela memperlihatkan layar tetapi menahan bezelnya"


def test_kotak_akrilik_yang_mudah_terguling_diperdalam() -> None:
    """Kotak akrilik tidak berkaki, jadi satu-satunya koreksi adalah casing yang lebih dalam."""
    d = make(LAMA[2][0], fabrication="laser_cut")
    assert d.verdict["ok"], d.verdict["checks"]
    assert d.verdict["facts"]["tip_deg"] >= 14
    if len(d.rounds) > 1:
        assert any("diperdalam" in c for r in d.rounds for c in r["changes"]) and d.P["box"]["D"] > 34


# ------------------------------------------------------------------ mutasi: verifikator harus menangkapnya
def moved(d, ref: str, v: tuple[float, float, float]):
    return [replace(c, solids=[Pos(*v) * s for s in c.solids]) if c.ref == ref else c for c in d.placed]


def test_komponen_menembus_dinding_ketahuan(fan) -> None:
    assert "clash" in again(fan, placed=moved(fan, "U1", (0, 4, 0)))


def test_komponen_melayang_ketahuan(fan) -> None:
    bt = next(c.ref for c in fan.placed if c.ref.startswith("BT"))
    assert "seated" in again(fan, placed=moved(fan, bt, (0, -6, 0)))


def test_holder_berkaki_solder_maupun_berkabel_sama_sama_muat(fan) -> None:
    """Holder paralel yang umum dijual punya kaki solder di bawahnya, bukan kabel. Dilihat di halaman toko 23 Desember 2026."""
    c = next(q for q in fan.placed if q.cid.startswith("holder-18650"))
    d, cells = registry.get(c.cid)["dims"], registry.get(c.cid)["spec"]["cells"]
    for side in (-1, 1):
        for i in range(cells):
            pin = c.loc * (Pos(side * (d["w"] / 2 - 3), (i - (cells - 1) / 2) * 19.4, -3.6) * Box(2, 3, 3.6, align=(Align.CENTER, Align.CENTER, Align.MIN)))
            for name, part in fan.parts.items():
                hit = part & pin
                assert sum(s.volume for s in (hit.solids() if hit else [])) < 0.05, f"kaki solder menabrak {name}"


def test_potongan_lepas_ketahuan(fan) -> None:
    stray = Part([*fan.parts["cover"].solids(), *(Pos(0, 200, 0) * Box(5, 5, 5)).solids()])
    assert "solid" in again(fan, parts={**fan.parts, "cover": stray})


def test_dinding_tipis_ketahuan(fan) -> None:
    b = fan.P["box"]
    carve = Pos(-b["Wo"] / 2 + 1.2 + 5, b["Do"] / 2, b["Ho"] * 0.6) * Box(10, 26, 60)      # dinding kiri tinggal 1,2 - 0,7 mm
    thin = fan.parts["body"] - Pos(-0.7, 0, 0) * carve
    assert "thickness" in again(fan, parts={**fan.parts, "body": thin})


def test_gril_tertutup_ketahuan(fan) -> None:
    g = next(f for f in fan.P["front"] if f.get("shape") == "grille")
    plug = Pos(g["at"][0], 1.2, g["at"][1]) * Rotation(90, 0, 0) * Cylinder(g["d"] / 2 - 8, 2.0)
    assert "airflow" in again(fan, parts={**fan.parts, "body": fan.parts["body"] + plug})


def test_celah_gril_terlalu_lebar_ketahuan(fan) -> None:
    P = copy.deepcopy(fan.P)
    P["grille"]["gap"] = 13.0
    assert "finger" in again(fan, P=P)


def test_port_usb_terhalang_ketahuan(fan) -> None:
    port = next(f for f in fan.P["right"] if f.get("port"))
    y, z = port["at"]
    lid = Pos(fan.P["box"]["Wo"] / 2 - 1.2, y, z) * Box(2.4, 9, 14)
    assert "access" in again(fan, parts={**fan.parts, "body": fan.parts["body"] + lid})


def test_lubang_sekrup_meleset_ketahuan(fan) -> None:
    assert "screws" in again(fan, parts={**fan.parts, "cover": Pos(3, 0, 0) * fan.parts["cover"]})


def test_meja_cetak_kecil_dan_batas_ukuran_ketahuan(fan) -> None:
    assert "bed" in again(fan, rules={**fan.rules, "bed": [120, 120, 120]})
    small = fan.spec.model_copy(deep=True)
    small.max_dims.h = 150
    assert "size" in again(fan, spec=small)


def test_mudah_terguling_ketahuan(fan) -> None:
    b = fan.P["box"]
    tower = Pos(0, 6, b["Ho"] + 100) * Box(60, 12, 260)
    assert "stability" in again(fan, parts={**fan.parts, "body": fan.parts["body"] + tower})


# ------------------------------------------------------------------ kode topologi dan kotak pasir
@pytest.mark.parametrize("which", ["fan", "laser"])
def test_kode_bawaan_menghasilkan_bentuk_yang_sama(which, request) -> None:
    d = request.getfixturevalue(which)
    got = sandbox.run(standard_code(d.rules["method"]), d.P)
    assert set(got) == set(d.parts)
    for k, p in got.items():
        assert math.isclose(p.volume, d.parts[k].volume, rel_tol=1e-4), k


@pytest.mark.parametrize("code", [
    "import os\ndef build(P): return {}", "from pathlib import Path\ndef build(P): return {}", "def build(P):\n    open('x','w')\n    return {}",
    "def build(P): return ().__class__.__bases__[0].__subclasses__()", "import build123d\ndef build(P): return build123d.exporters3d.os.system('id')",
    "from build123d import import_step\ndef build(P): return {'a': import_step('/etc/passwd')}", "def build(P): return getattr(P, 'x')", "def buat(P): return {}", "def build(P)\n  return {}",
    "from build123d import *\ndef build(P):\n    export_stl(Box(1,1,1), '/tmp/x')", "import build123d.exporters3d\ndef build(P): return {}",
])
def test_kode_terlarang_ditolak_sebelum_jalan(code) -> None:
    with pytest.raises(sandbox.CodeError):
        sandbox.check(code)


def test_kode_macet_dan_galat_dilaporkan(fan) -> None:
    with pytest.raises(sandbox.CodeError, match="dihentikan"):
        sandbox.run("def build(P):\n    while True:\n        pass\n", fan.P, timeout=6)
    with pytest.raises(sandbox.CodeError, match="baris 2"):
        sandbox.run("def build(P):\n    return {'a': 1 / 0}\n", fan.P)
    with pytest.raises(sandbox.CodeError, match="dict"):
        sandbox.run("def build(P):\n    return 5\n", fan.P)


def test_kode_yang_diubah_dipakai_dan_tetap_diperiksa(fan) -> None:
    code = fan.code.replace("def build(P: dict) -> dict[str, Part]:", "def lama(P: dict) -> dict[str, Part]:", 1)
    assert code != fan.code
    code += "\n\ndef build(P):\n    parts = lama(P)\n    parts['body'] = parts['body'] - Pos(0, P['box']['Do'] / 2, 0) * Box(20, 6, 30)\n    return parts\n"
    d = design(fan.spec, fan.plan, code=code)
    assert d.custom and d.verdict["ok"] and d.parts["body"].volume < fan.parts["body"].volume


# ------------------------------------------------------------------ berkas keluaran
def test_step_stl_dan_gambar_teknik(fan, tmp_path) -> None:
    out = export.solids(fan, tmp_path)
    kinds = {f["kind"] for f in out}
    assert {"STEP", "STL"} <= kinds
    whole = next(p for p in tmp_path.rglob("*.step") if "rakit" in p.name or "assembly" in p.name or len(import_step(str(p)).solids()) > 5)
    assert len(import_step(str(whole)).solids()) >= len(fan.parts) + 4
    for f in tmp_path.rglob("*.stl"):
        n = int.from_bytes(f.read_bytes()[80:84], "little")
        assert n > 100 and f.stat().st_size == 84 + 50 * n
    sheets = drawings(fan.spec, fan.P, fan.parts, fan.placed, pieces(fan.parts, fan.placed, fan.P, fan.spec), {"project": "Uji", "version": "v1", "date": "1 Jan 2026", "material": "PETG", "tolerance": "±0,2"})
    text = " ".join(s.svg() for _, s, _ in sheets)
    assert len(sheets) == 3
    w, h, _ = fan.verdict["facts"]["size"]
    for want in (f"{fan.P['box']['Wo']:.1f}".replace(".", ",").removesuffix(",0"), "A-A"):
        assert want in text, want


def test_dxf_laser_ditambah_setengah_lebar_potong(laser, tmp_path) -> None:
    import ezdxf
    from ezdxf import bbox
    path = tmp_path / "potong.dxf"
    facts = export.laser_dxf(laser, path)
    assert facts["cut_m"] > 1
    doc = ezdxf.readfile(path)
    layers = {e.dxf.layer for e in doc.modelspace()}
    assert layers, "harus ada garis potong"
    size = bbox.extents(doc.modelspace()).size
    assert size.x <= 600 + 1 and size.y > 50


# ------------------------------------------------------------------ batas yang mustahil
def test_ukuran_mustahil_ditolak_dengan_alasan() -> None:
    with pytest.raises(DesignError) as e:
        make("kipas portabel baterai tahan 5 jam maksimal 6 cm")
    assert "Longgarkan" in str(e.value) and e.value.rounds


def test_ukuran_sempit_diselesaikan_dengan_mengganti_komponen() -> None:
    d = make("Kipas portabel baterai cas USB-C maksimal 11 cm dicetak 3D")
    assert d.verdict["ok"] and max(d.verdict["facts"]["size"]) <= 110.05


def test_ukuran_di_tabel_kecocokan_tidak_pernah_terpotong() -> None:
    """Angka yang terpotong di gambar teknik lebih berbahaya daripada tidak ada angka."""
    ids = [c["id"] for c in registry.all() if measures(c)]
    for part in range(0, len(ids), 8):
        s = Sheet(420, 297, "Uji")
        fit_table(s, 280, [SimpleNamespace(cid=c, external=False, solids=[1]) for c in [*ids[part:part + 8], ids[part]]], 10, {}, "1 Jan 2026")
        texts = [t[2] for t in s.texts]
        assert not [t for t in texts if t.endswith("…")], "tidak boleh ada isi tabel yang terpotong"
        assert all(size_text(registry.get(c)) in texts for c in ids[part:part + 8])
    assert size_text(registry.get("cell-18650-2600")) == "65 × Ø18,4" and size_text(registry.get("jack-dc-022b")) == "Ø7,7"


def test_gambar_rakitan_memuat_ukuran_komponen_dan_kecocokannya(fan) -> None:
    """Pembuat casing harus tahu ukuran mana yang sudah dipastikan sama dengan barangnya."""
    meta = {"project": "Uji", "version": "v1", "date": "1 Jan 2026", "material": "PETG", "tolerance": "±0,2"}
    ids = [c.cid for c in fan.placed if not c.external and c.solids]
    fits = {ids[0]: {"state": "ok"}, ids[1]: {"state": "diff"}}
    sheet = drawings(fan.spec, fan.P, fan.parts, fan.placed, pieces(fan.parts, fan.placed, fan.P, fan.spec), meta, fits)[0][1]
    texts = [t[2] for t in sheet.texts]
    assert "Ukuran komponen dan kecocokan dengan barang" in texts
    assert "Sama" in texts and "BEDA" in texts and "Belum pasti" in texts
    assert "37 × 17 × 14" in texts and any("Ukur dulu" in t for t in texts)
    assert min(t[1] for t in sheet.texts if t[0] >= 270 and t[2] in ("Sama", "BEDA", "Belum pasti")) > 50, "tabel tidak boleh menimpa kepala gambar"


def guide_of(d) -> dict:
    from protomaker.output.guide import build
    from protomaker.output.wires import wire_list
    centers = {c.ref: tuple(c.solids[0].center()) for c in d.placed if c.solids}
    return build(d.spec, d.plan, d.circuit, d.P, list(d.parts), wire_list(d.circuit, centers), d.verdict["facts"], None)


def test_panduan_memastikan_holder_paralel_sebelum_disambung(fan) -> None:
    """Holder dua slot yang berkabel sering dirangkai seri: 8,4 V langsung masuk ke charger satu sel."""
    steps = guide_of(fan)["steps"]
    at = next(i for i, s in enumerate(steps) if "holder" in s["title"])
    assert at < next(i for i, s in enumerate(steps) if s["wires"]), "diperiksa sebelum kabel pertama disolder"
    assert at < next(i for i, s in enumerate(steps) if "papan" in s["title"]), "diperiksa sebelum holdernya diikat"
    text = " ".join([*steps[at]["body"], *steps[at]["warn"], *(f"{c['point']} {c['expect']}" for c in steps[at]["checks"])])
    assert "3 sampai 4,2 V" in text and "seri" in text and "lepas lagi" in text and "charger" in text
    tie = " ".join(b for s in steps if "papan" in s["title"] for b in s["body"])
    assert "kaki solder" in tie and "4 mm" in tie, "holder berkaki solder punya ruang di bawahnya"


def test_panduan_holder_satu_sel_tidak_menyebut_paralel() -> None:
    d = make("Speaker Bluetooth portabel dengan baterai, dicas lewat USB-C, dicetak 3D")
    assert "holder-18650-1" in {n.component_id for n in d.circuit.nodes.values()}
    steps = guide_of(d)["steps"]
    assert not any("holder" in s["title"] for s in steps)
    assert any("kaki solder" in b for s in steps for b in s["body"])


def test_soket_dipasang_dari_sisi_kepalanya(fan) -> None:
    """Kepala soket digambar di luar dan lebih lebar dari lubangnya, jadi tidak mungkin dimasukkan dari dalam."""
    jack = next(n.comp for n in fan.circuit.nodes.values() if n.comp["class"] == "dc_jack")
    assert next(s for s in jack["shape"] if s["k"] == "ring").get("outer") and jack["dims"]["w"] > jack["mount"]["hole"]
    text = " ".join(b for s in guide_of(fan)["steps"] if "panel" in s["title"] for b in s["body"])
    assert "masukkan soket dari luar" in text and "mur dari dalam" in text and "soket dari dalam" not in text


def test_langkah_mengukur_menyebut_yang_menentukan_casing(fan) -> None:
    """Yang diukur ukuran yang dipakai gambar: ulir soketnya, bukan kepalanya. Alasannya juga harus benar."""
    first = guide_of(fan)["steps"][0]
    want = {c["point"]: c["expect"] for c in first["checks"]}
    jack = next(k for k in want if "DC-022K" in k)
    assert "ulir" in jack and want[jack] == "Ø11,6 mm"
    for n in fan.circuit.nodes.values():
        if n.comp["name"] in want:
            assert want[n.comp["name"]] == size_text(n.comp) + " mm", n.comp["id"]
    assert any(n.comp["dims_source"] == "datasheet" and any(n.comp["name"] in k for k in want) for n in fan.circuit.nodes.values())
    assert "belum berasal dari datasheet" not in " ".join(first["body"]), "sebagian ukurannya memang dari datasheet"


def test_ukuran_yang_harus_dicocokkan_selalu_terisi() -> None:
    from protomaker.circuit.graph import from_dict
    from protomaker.output.guide import measure_list
    seen = set()
    for idea in [*LAMA, *BARU][::3]:
        r = parse(idea[0])
        s = apply_answers(r["spec"], {}, r["questions"])
        for x in measure_list(from_dict(plan(s)["circuit"]), None):
            seen.add(x["component_id"])
            assert re.match(r"Ø?\d", x["expected"]), x
    assert len(seen) > 12
