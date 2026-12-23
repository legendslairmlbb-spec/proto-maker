"""Hasil ukur dan ukuran penjual yang disetujui harus mengubah semua yang ikut digambar: lubang, bingkai, dan bentuk 3D."""

from __future__ import annotations

import pytest

from protomaker.market.resolve import resolve
from protomaker.registry import SOURCE_LABEL, TRUSTED, measures, registry, resize


def test_saklar_yang_lebih_besar_melebarkan_lubangnya() -> None:
    c = registry.get("switch-kcd1")
    got = resize(c, {"w": 23, "h": 15})
    assert got["mount"]["bezel"] == {"w": 23, "h": 15}
    assert got["mount"]["cut"]["w"] == pytest.approx(21.2) and got["mount"]["cut"]["h"] == 13.0
    assert [v for _, v in got["mount"]["cut"]["by_t"]] == pytest.approx([21.0, 21.2, 21.4])


def test_diameter_ulir_menentukan_lubang_panel() -> None:
    c = registry.get("jack-dc-022b")
    got = resize(c, {"hole": 11})
    assert got["mount"]["thread"] == 11 and got["mount"]["hole"] == pytest.approx(11.5)
    assert got["mount"]["keep_d"] > c["mount"]["keep_d"]
    assert got["shape"][0]["d"] == pytest.approx(11) and got["dims"] == c["dims"], "ulir yang digambar ikut berubah"


def test_servo() -> None:
    got = resize(registry.get("servo-sg90"), {"w": 23.3, "h": 12.5})["mount"]
    assert got["cut"] == {"w": pytest.approx(23.9), "h": pytest.approx(13.1)}
    assert got["holes"]["pitch"] == pytest.approx(28.1) and got["flange"]["w"] == pytest.approx(32.9)


def test_layar_bertiang_memindahkan_lubang_bautnya() -> None:
    got = resize(registry.get("display-lcd1602"), {"w": 82, "h": 36})["mount"]
    assert got["pcb"]["w"] == 82 and got["holes"]["pu"] == pytest.approx(77) and got["holes"]["pv"] == 31


def test_speaker_bulat() -> None:
    got = resize(registry.get("speaker-40mm"), {"w": 50, "d": 24})
    assert got["dims"] == {"w": 50, "h": 50, "d": 24}, "diameter berlaku untuk kedua sisi"
    assert got["mount"]["ring_d"] == pytest.approx(50.6) and got["mount"]["windows"][0]["d"] == pytest.approx(43.75)
    assert got["shape"][0]["d"] == 50 and got["mount"]["pcb"] == {"w": 50, "h": 50, "t": 24}


def test_kipas_tetap_persegi_dan_jarak_lubangnya_mengikuti_ukuran_rangka() -> None:
    got = resize(registry.get("fan-120x25-12v"), {"w": 92, "d": 25})
    assert got["dims"]["h"] == 92 and got["mount"]["holes"]["pitch"] == 82.5 and got["shape"][0]["pitch"] == 82.5
    assert got["mount"]["bore"] < 92 and got["shape"][0]["size"] == 92
    assert resize(registry.get("fan-120x25-12v"), {"w": 119.5})["mount"]["holes"]["pitch"] == 105, "selisih kecil tidak menggeser lubang baut"


def test_sel_baterai() -> None:
    got = resize(registry.get("cell-18650-2600"), {"w": 69, "h": 18.6})
    assert got["dims"] == {"w": 69, "h": 18.6, "d": 18.6} and got["shape"][0]["h"] == 69 and got["shape"][0]["d"] == 18.6


def test_ukuran_penjual_yang_disetujui_dibedakan_dari_hasil_ukur() -> None:
    cid = "boost-mt3608"
    try:
        got = registry.set_measured(cid, {"w": 38, "h": 17.5}, source="listing", ref="Shopee: Modul MT3608 Step Up")
        assert (got["dims_source"], got["dims_ref"]) == ("listing", "Shopee: Modul MT3608 Step Up")
        assert got["dims"] == {"w": 38, "h": 17.5, "d": 14}, "sisi yang tidak ditulis penjual tetap memakai ukuran lama"
        assert "listing" in SOURCE_LABEL and "listing" not in TRUSTED
        assert registry.set_measured(cid, {"w": 36.8, "h": 17.4, "d": 13.5})["dims_source"] == "measured"
    finally:
        assert registry.set_measured(cid, {})["dims"] == {"w": 37, "h": 17, "d": 14}


def test_ukuran_ngawur_ditolak() -> None:
    for bad in ({"w": 0.01}, {"hole": 9000}):
        with pytest.raises(ValueError):
            registry.set_measured("jack-dc-022b", bad)


def test_dua_model_soket_dc_yang_judulnya_mirip_dibedakan() -> None:
    """DC-022B berulir 7,7 mm dan DC-022K berulir 11,6 mm. Lubang untuk yang satu tidak bisa dipakai untuk yang lain."""
    ok = lambda title: {m.component_id for m in resolve(title, registry.all(), 6) if m.status == "accept"}      # noqa: E731
    assert ok("Soket DC Female 5.5 x 2.1mm Panel Mount Power Jack Connector Charging Interface DC-022K") == {"jack-dc-022k"}
    assert ok("Soket DC Female 5.5 x 2.1mm Panel Mount Connector Jack Power Supply with Nut DC Socket DC-022B") == {"jack-dc-022b"}
    assert ok("SOCKET SOKET DC MUR 2.1X5.5MM PANEL MOUNT FEMALE POWER SUPPLY BULAT") == {"jack-dc-022k", "jack-dc-022b"}, "judulnya tidak menyebut model, jadi fotonya yang menentukan"
    assert ok("Soket DC-099 metal 5.5x2.1mm panel mount mur") == set()
    assert measures(registry.get("jack-dc-022k"))[0]["mm"] == 11.6 and measures(registry.get("jack-dc-022b"))[0]["mm"] == 7.7


def test_barang_yang_sering_tertukar_disebut_di_registry() -> None:
    for a, b in (("jack-dc-022k", "DC-022B"), ("jack-dc-022b", "DC-022K")):
        assert b in registry.get(a)["alike"]


def test_gambar_soket_dc_menampakkan_lubang_colokan() -> None:
    """Kartu rujukan dibandingkan dengan foto produk, jadi soket harus terlihat sebagai soket: berlubang, dengan pin di tengah."""
    for cid in ("jack-dc-022k", "jack-dc-022b"):
        c = registry.get(cid)
        ring = next(s for s in c["shape"] if s["k"] == "ring")
        assert ring["d"] == pytest.approx(c["dims"]["w"], abs=0.8) and 5.5 <= ring["d2"] < c["mount"]["thread"], cid
        assert any(s["k"] == "cyl" and s["d"] == 2.1 for s in c["shape"]), f"{cid}: pin tengah 2,1 mm"
        nut = next(s for s in c["shape"] if s["k"] == "hex")
        assert nut["size"] / 0.866 <= c["mount"]["keep_d"], f"{cid}: sudut mur masih di dalam ruang bebasnya"
