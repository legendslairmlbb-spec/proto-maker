"""Rangkaian: semua ide menghasilkan graph yang sah, dan validator menangkap rangkaian yang sengaja dirusak."""

from __future__ import annotations

import copy

import pytest
from data_ideas import BARU, LAMA

from protomaker.circuit import diagram
from protomaker.circuit.build import Choice
from protomaker.circuit.graph import from_dict
from protomaker.circuit.validate import validate
from protomaker.output.firmware import sketch
from protomaker.output.wires import wire_list
from protomaker.plan.planner import PlanError, plan
from protomaker.plan.savings import suggest, total_of
from protomaker.registry import registry
from protomaker.spec.parser import apply_answers, parse

FAN = LAMA[0][0]
IDEAS = [c[0] for c in LAMA + BARU]


def ready(idea):
    r = parse(idea)
    return apply_answers(r["spec"], {}, r["questions"])


@pytest.fixture(scope="module")
def fan():
    spec = ready(FAN)
    return spec, plan(spec)


@pytest.mark.parametrize("idea", IDEAS, ids=lambda s: s[:40])
def test_setiap_ide_punya_rangkaian_sah(idea) -> None:
    spec = ready(idea)
    try:
        p = plan(spec)
    except PlanError as e:
        pytest.skip(f"ditolak dengan alasan: {e}")
    failed = [c for c in p["validation"]["checks"] if c["status"] == "fail"]
    assert p["validation"]["ok"], failed
    c = from_dict(p["circuit"])
    pins = [tuple(x) for n in c.nets.values() for x in n.pins]
    assert len(pins) == len(set(pins)), "satu pin tidak boleh berada di dua sambungan"
    wired = {(w["net"], tuple(w[k])) for w in wire_list(c) for k in ("from", "to")}
    lonely = [(n.id, tuple(x)) for n in c.nets.values() if len(n.pins) > 1 for x in n.pins if (n.id, tuple(x)) not in wired and c.nodes[x[0]].slot != "adaptor"]
    assert not lonely, f"sambungan tanpa kabel: {lonely}"           # adaptor dicolok ke soket, jadi memang tanpa kabel
    d = diagram.build(c)
    assert {b["ref"] for b in d["blocks"]} == set(c.nodes)
    boxes = [(b["x"], b["y"], b["x"] + b["w"], b["y"] + b["h"]) for b in d["blocks"]]
    for i, a in enumerate(boxes):
        for b in boxes[i + 1:]:
            assert a[2] <= b[0] or b[2] <= a[0] or a[3] <= b[1] or b[3] <= a[1], "balok diagram bertumpuk"
    code = sketch(spec, c)
    assert (code is None) == (not any(n.elec["type"] == "mcu" for n in c.nodes.values()))


def broken(fan, change):
    spec, p = fan
    c = from_dict(copy.deepcopy(p["circuit"]))
    ch = Choice(**copy.deepcopy(p["choice"]))
    change(c, ch)
    r = validate(spec, ch, c)
    return {x["id"] for x in r["checks"] if x["status"] == "fail"}, r


def test_rangkaian_asli_lolos(fan) -> None:
    failed, r = broken(fan, lambda c, ch: None)
    assert not failed and r["ok"]


def drop(net, ref):
    def go(c, ch):
        c.nets[net].pins = [q for q in c.nets[net].pins if q[0] != ref]
    return go


def test_kabel_lepas_ketahuan(fan) -> None:
    fan_ref = next(n.ref for n in from_dict(fan[1]["circuit"]).nodes.values() if n.slot == "fan")
    assert "connected" in broken(fan, drop("V12", fan_ref))[0]
    assert "connected" in broken(fan, drop("GND", fan_ref))[0]


def test_hubung_singkat_ketahuan(fan) -> None:
    def go(c, ch):
        c.nets["V12"].pins.append(c.nets["GND"].pins.pop())
    assert "short" in broken(fan, go)[0]


def test_tegangan_salah_ketahuan(fan) -> None:
    def go(c, ch):
        next(n for n in c.nodes.values() if n.slot == "fan").component_id = "fan-120x25-5v"
    assert "voltage" in broken(fan, go)[0], "kipas 5 V di rel 12 V"


def test_arus_lebih_ketahuan(fan) -> None:
    def go(c, ch):
        for i in range(2, 7):
            c.add(f"M{i}", "fan-120x25-12v", "fan")
            c.nets["V12"].pins.append((f"M{i}", plus))
            c.nets["GND"].pins.append((f"M{i}", minus))
    plus, minus = (p["name"] for p in registry.get("fan-120x25-12v")["pins"])
    failed, _ = broken(fan, go)
    assert {"charger_out"} <= failed and any(f.endswith("_current") for f in failed), failed


def test_proteksi_baterai_yang_dilewati_ketahuan(fan) -> None:
    def go(c, ch):
        u = next(n.ref for n in c.nodes.values() if n.slot == "charger")
        c.nets["GND"].pins = [q for q in c.nets["GND"].pins if q != (u, "OUT−")]
        c.nets["BATN"].pins.append((u, "OUT−"))
    assert "low_side" in broken(fan, go)[0]


def test_empat_sel_paralel_dipasangi_sekring() -> None:
    spec = ready("lampu belajar led portabel, tahan 8 jam, budget 200.000")
    p = plan(spec, cells=4)
    c = from_dict(p["circuit"])
    at = {n.slot: n.ref for n in c.nodes.values()}
    assert (at["fuse"], "1") in c.nets["BATP"].pins and any(r == at["holder"] for r, _ in c.nets["BATP"].pins), "sekring ada di kabel plus holder"
    assert any(r == at["charger"] for r, _ in c.nets["BATF"].pins) and "fuse-inline-5a" in {ln["component_id"] for ln in p["lines"]}
    assert "fuse" in {x["id"] for x in p["validation"]["checks"] if x["status"] == "pass"}
    # Sekringnya dilewati: holder langsung ke charger.
    c.nets["BATP"].pins = [q for q in c.nets["BATP"].pins + c.nets.pop("BATF").pins if q[0] != at["fuse"]]
    del c.nodes[at["fuse"]]
    assert "fuse" in {x["id"] for x in validate(spec, Choice(**p["choice"]), c)["checks"] if x["status"] == "fail"}
    assert "fuse" not in {n["slot"] for n in plan(spec, cells=2)["circuit"]["nodes"]}


def test_dioda_kekecilan_ketahuan() -> None:
    p = plan(ready(FAN), fixed={"solar": "solar-6v-6w", "diode": "diode-1n5819"})
    assert "diode" in {c["id"] for c in p["validation"]["checks"] if c["status"] == "fail"}, "dioda 1 A tidak cukup untuk panel 6 W"


def test_step_up_keluar_rentang_ketahuan(fan) -> None:
    def go(c, ch):
        next(n for n in c.nodes.values() if n.slot == "boost").set_v = 30.0
    failed, _ = broken(fan, go)
    assert any(f.endswith("_range") for f in failed)


def test_sinyal_5v_ke_pin_esp32_diturunkan() -> None:
    p = plan(ready("Pemantau ketinggian air tandon pakai sensor ultrasonik, layar OLED, WiFi, adaptor 12V"))
    c = from_dict(p["circuit"])
    assert sum(n.slot == "divider" for n in c.nodes.values()) == 2, "pin ECHO 5 V harus lewat pembagi tegangan"
    echo = next(n for n in c.nets.values() if n.name.endswith("(dibagi 3,3 V)"))
    echo.v = (0, 5.0)
    r = validate(ready("sensor jarak wifi pakai adaptor 12v"), Choice(**p["choice"]), c)
    assert "logic" in {x["id"] for x in r["checks"] if x["status"] == "fail"}


# ------------------------------------------------------------------ perencana
def test_kipas_memenuhi_target(fan) -> None:
    spec, p = fan
    f = p["validation"]["facts"]
    assert f["runtime_h"] >= spec.runtime_h * 0.95
    assert total_of(p) <= spec.budget, "biaya elektronik dengan ongkir harus di bawah anggaran"


def test_pilihan_dan_larangan_dipatuhi(fan) -> None:
    spec, p = fan
    used = {s["slot"]: s["component_id"] for s in p["slots"]}
    other = plan(spec, avoid={used["boost"]})
    assert used["boost"] not in {s["component_id"] for s in other["slots"]}
    fixed = plan(spec, fixed={"solar": "solar-6v-1w"})
    assert "solar-6v-1w" in {s["component_id"] for s in fixed["slots"]}


def test_usulan_hemat_benar_benar_lebih_murah(fan) -> None:
    spec, p = fan
    now = total_of(p)
    tips = suggest(spec, p, {}, set(), None)
    for t in tips:
        q = plan(spec, fixed=t["fixed"], cells=t["cells"])
        assert q["validation"]["ok"] and total_of(q) < now, t
        assert abs((now - total_of(q)) - t["saves"]) <= 1, t


def test_batas_ukuran_mengecilkan_kipas() -> None:
    p = plan(ready("kipas meja portabel baterai maksimal 11 cm"))
    size = next(registry.get(s["component_id"])["spec"]["size_mm"] for s in p["slots"] if s["slot"] == "fan")
    assert size <= 92
