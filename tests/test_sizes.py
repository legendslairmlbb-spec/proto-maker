"""Ukuran yang ditulis penjual dibandingkan dengan ukuran di gambar teknik."""

from __future__ import annotations

import pytest

from protomaker.market import sizes
from protomaker.registry import measures, registry


def judge(cid: str, title: str = "", description: str = "", variant: str | None = None, photo: list[dict] | None = None) -> dict:
    return sizes.judge(registry.get(cid), title=title, description=description, variant=variant, photo=photo)


# Deskripsi bertanda * disalin dari halaman produk Tokopedia yang dibaca 22 Desember 2026.
CASES = [
    # papan modul: penyangganya hanya longgar 0,25 mm tiap sisi
    ("charger-tp4056-c", "", "Ukuran PCB: 28 x 17 mm", "same"),
    ("charger-tp4056-c", "", "Size : 2.8cm*1.7cm", "same"),
    ("charger-tp4056-c", "", "Dimensi 26mm x 17mm", "near"),
    ("charger-tp4056-c", "", "Ukuran modul 25 x 19 x 10mm", "diff"),
    ("charger-tp4056-c", "", "Ukuran paket: 10 x 10 x 5 cm", "missing"),
    ("charger-tp4056-c", "", "Dimensi kemasan 28 x 17 mm", "missing"),
    ("charger-tp4056-c", "", "Input 5V, arus 1A, lubang baut 3mm, panjang kabel 20cm", "missing"),
    ("boost-mt3608", "", "Ukuran modul 36mm * 17mm * 14mm", "same"),
    ("boost-mt3608", "", "Dimensi (P x L x T): 36 x 17 x 14 mm", "same"),
    ("boost-mt3608", "", "Panjang: 36 mm\nLebar: 17 mm\nTinggi: 14 mm", "same"),
    ("boost-mt3608", "", "Panjang Produk: 36 mm\nLebar Produk: 17 mm", "same"),
    ("boost-mt3608", "", "36mm(L) x 17mm(W) x 14mm(H)", "same"),
    ("boost-mt3608", "", "Dimensi: 17 x 36 mm", "same"),
    ("boost-mt3608", "", "Dimensi : 30 x 17 x 14 mm", "diff"),
    ("boost-mt3608", "MT3608 DC-DC 2A Step Up Boost Converter Module Mini Power Booster", "Versi Mini XL6009 yaitu MT3608 dengan ukuran yang mungil hanya 37x17x6mm sehingga lebih mudah di implementasikan.\nEfficiency: 93%\nDimensi: 37mm x 17mm x 6mm", "same"),      # *
    ("boost-mt3608", "", "Ukuran modul 5 x 2 cm", "diff"),
    ("boost-mt3608", "STEP UP MODULE BOOST DC DC MT3608 2A 2V-24V TO 5V-28V", "Arus keluaran : 2A. Tegangan masukkan : DC 2V-24V", "missing"),
    ("mcu-esp32-devkit", "", "Ukuran : 5.5cm x 2.8cm", "diff"),
    ("mcu-esp32-devkit", "", "Dimensi board 51.5 x 28 mm", "same"),
    ("relay-1ch-5v", "", "Ukuran: 50*26*18.5mm", "same"),
    ("amp-bt-ct14", "", "Bluetooth 4.2, 5W + 5W, 3.7-5V", "missing"),
    ("amp-bt-ct14", "Power Amplifier Board Stereo Bluetooth 2x5W", "Ukuran board 30x25mm", "same"),
    # holder dan baterai
    ("holder-18650-2p", "", "Dimensi : 7,7 x 4 x 2,1 cm. Bahan ABS.", "same"),                                                                                # *
    ("holder-18650-2p", "", "1 slot 7,7*2,1*2,1 cm, 2 slot 7,7*4*2,1 cm, 3 slot 7,7*6*2,1 cm, 4 slot 7,7*8*2,1 cm", "same"),                                  # *
    ("holder-18650-1", "", "Ukuran 95 x 21 x 21 mm (dengan pegas panjang)", "diff"),
    ("cell-18650-2600", "DMEGC INR18650-26E 2600mAh 15A Li-ion 18650", "", "type"),
    ("cell-18650-2600", "Baterai 18650 2600mAh button top", "Panjang 69 mm karena ada proteksi", "diff"),
    # kipas
    ("fan-120x25-12v", "Fan DC 12V 24V 12x12 cm / Kipas 12cm DC 12V 24V tebal 2.5 cm", "Ukuran: 120 x 120 x 25mm. Panjang Kabel: +/- 29cm", "same"),             # *
    ("fan-120x25-12v", "Kipas Angin Pendingin Internal Fan DC 12025 DC 12V - Cooling Fan ukuran 120mm x 120mm x 25mm", "", "same"),                             # *
    ("fan-120x25-12v", "fan san ace 120 fan sanyo denki 12v 0,21a ukuran 12 x 2,5cm", "", "same"),                                                              # *
    ("fan-120x25-12v", "Kipas DC 12V 12x12x3.8 cm", "", "diff"),
    ("fan-120x25-12v", "Kipas DC 12V 12cm", "", "part"),
    ("fan-120x25-12v", "Fan case 12cm hitam Dc 12v for cpu - Kipas casing komputer 120mm black", "Model : Fan Casing - Hitam\nUkuran : 12 x 12 x 3\nBerat (g) : 200g", "near"),      # * 2,5 cm dibulatkan jadi 3
    ("holder-18650-2p", "", "Ukuran 8 x 4 x 2 cm", "near"),
    ("fan-80x25-5v", "Kipas USB 5V 8cm 8015 tebal 15mm", "", "diff"),
    # komponen panel: yang penting diameter ulirnya, bukan ukuran colokan
    ("jack-dc-022b", "SOCKET DC MUR 2.1X5.5MM PANEL MOUNT", "Diameter lobang: 5.5mm. Diameter as: 2.1mm", "missing"),                                        # *
    ("jack-dc-022b", "", "Diameter ulir 8 mm", "same"),
    ("jack-dc-022b", "", "Lubang panel: 8mm", "same"),
    ("jack-dc-022b", "Jack DC panel lubang 12mm 5.5x2.1", "", "diff"),
    ("jack-dc-022k", "SOCKET DC MUR 2.1X5.5MM PANEL MOUNT", "Diameter lobang: 5.5mm. Diameter as: 2.1mm", "missing"),                                        # *
    ("jack-dc-022k", "", "Diameter ulir 11,6 mm", "same"),
    ("jack-dc-022k", "", "Lubang panel 12 mm", "same"),
    ("jack-dc-022k", "", "Diameter drat 8 mm", "diff"),
    ("button-12mm", "Push button 12mm panel mount", "", "same"),
    ("button-12mm", "", "Diameter drat 16 mm", "diff"),
    ("switch-kcd1", "Rocker Switch KCD21 15×21mm – 2 Pin SPST", "", "same"),                                                                                  # *
    ("switch-kcd1", "", "Ukuran lubang 19 x 13 mm", "same"),
    ("switch-kcd1", "Saklar KCD4 31 x 25 mm", "", "diff"),
    # layar dan sensor
    ("display-oled-096", "OLED 0.96 inch 128x64 I2C", "Resolusi 128 x 64", "missing"),
    ("display-oled-096", "", "Ukuran PCB 27 x 27 mm, area layar 21.7 x 10.9 mm", "same"),
    ("sensor-dht22", "", "Dimensi 40 x 23 mm", "diff"),
    ("sensor-pir-sr501", "", "Dimensi 32mm*24mm", "same"),
    ("speaker-40mm", "Speaker 4 ohm 3W diameter 40mm", "", "same"),
    ("speaker-40mm", "", "Diameter 50 mm", "diff"),
    ("servo-sg90", "", "Dimensi: 23 x 12.2 x 29 mm", "same"),
    ("solar-6v-1w", "Panel surya 6V 1W 110x60mm", "", "same"),
    ("solar-6v-1w", "Panel surya 6V 1W 100x80mm", "", "diff"),
]


@pytest.mark.parametrize("cid,title,description,want", CASES)
def test_ukuran_dinilai_benar(cid, title, description, want) -> None:
    got = judge(cid, title, description)
    assert got["state"] == want, got


def test_selisihnya_disebut_dalam_mm() -> None:
    got = judge("charger-tp4056-c", description="Ukuran modul 25 x 19 mm")
    rows = {r["key"]: r for r in got["rows"]}
    assert rows["h"]["want"] == 17.3 and rows["h"]["got"] == 19 and rows["h"]["state"] == "diff"
    assert "1,7 mm" in got["note"] and "lebih besar" in got["note"]


def test_ukuran_yang_dibulatkan_ke_sentimeter_tidak_langsung_dianggap_beda() -> None:
    got = judge("fan-120x25-12v", "Kipas casing komputer 120mm", "Ukuran : 12 x 12 x 3 cm")
    assert got["state"] == "near" and "cm bulat" in got["note"], got
    assert judge("fan-120x25-12v", "Kipas casing komputer 120mm", "Tebal 3 cm")["state"] == "near"
    assert judge("fan-120x25-12v", "Kipas casing komputer 120mm", "Tebal 3,8 cm")["state"] == "diff"
    assert judge("fan-120x25-12v", "Kipas casing komputer 120mm", "Tebal 30 mm")["state"] == "diff", "milimeter tidak dibulatkan sejauh itu"


def test_varian_terpilih_didahulukan() -> None:
    text = "Varian A 36 x 17 mm. Varian B 43 x 21 mm"
    assert judge("boost-mt3608", description=text, variant="A 36x17mm")["state"] == "same"
    assert judge("boost-mt3608", description="Ukuran 36 x 17 mm", variant="Jumbo 43 x 21 mm")["state"] == "diff"


def test_satuan_yang_tidak_ditulis_dicocokkan_dua_arah() -> None:
    assert judge("boost-mt3608", description="Ukuran 36 x 17 x 14")["state"] == "same"
    assert judge("boost-mt3608", description="Ukuran 3.6 x 1.7 x 1.4")["state"] == "same"


def test_ukuran_yang_tertulis_di_foto_ikut_dihitung() -> None:
    photo = [{"what": "panjang", "value": 36, "unit": "mm"}, {"what": "lebar", "value": 17, "unit": "mm"}]
    got = judge("boost-mt3608", photo=photo)
    assert got["state"] == "same" and {r["source"] for r in got["rows"]} == {"foto"}
    assert judge("boost-mt3608", photo=[{"what": "panjang", "value": 4.3, "unit": "cm"}, {"what": "lebar", "value": 2.1, "unit": "cm"}])["state"] == "diff"


def test_ukuran_ngawur_dari_foto_diabaikan() -> None:
    for bad in ([{"what": "panjang", "value": "abc", "unit": "mm"}], [{"what": None}], ["x"], [{"what": "panjang", "value": -4, "unit": "mm"}], None):
        assert judge("boost-mt3608", photo=bad)["state"] == "missing"


@pytest.mark.parametrize("text", ["", "x" * 5000, "1x1x1x1x1x1", "x x x mm", "99999999999999999999 x 1 mm", "Ukuran: - x - x - mm", "½ x ¾ cm", "🔥 36️⃣ x 17"])
def test_teks_aneh_tidak_menjatuhkan(text) -> None:
    for cid in ("boost-mt3608", "fan-120x25-12v", "jack-dc-022b"):
        assert judge(cid, text, text)["state"] in ("missing", "part", "diff", "near", "same", "type")


def test_ukuran_penting_tersedia_untuk_semua_komponen_di_casing() -> None:
    for c in registry.all():
        kind = c["mount"]["type"]
        got = measures(c)
        assert bool(got) == (kind not in ("external", "inline", "fastener", "material", "light")), c["id"]
        assert all(m["mm"] > 0 and m["over"] >= 0 and m["under"] >= 0 and m["label"] for m in got)


def test_kutipan_tidak_memotong_kata() -> None:
    got = judge("switch-kcd1", title="Rocker Switch Saklar Power KCD21 15×21mm – 2 Pin SPST 250V 6A / 125V 10A Warna Merah")
    assert got["rows"][0]["text"] == "saklar power kcd21 15x21mm"
    long = judge("boost-mt3608", description="Dimensi modul (termasuk konektor yang sudah disolder dan kaki) adalah 36 x 17 x 14 mm")
    assert long["rows"][0]["text"].split()[0] in "dimensi modul termasuk konektor yang sudah disolder dan kaki) adalah".split()


def test_tinggi_yang_jauh_lebih_rendah_disebut_apa_adanya() -> None:
    """Penjual MT3608 menulis tinggi 6 mm tanpa trimpot yang berdiri. Barangnya tetap muat, tetapi jangan disebut sama 14 mm."""
    got = judge("boost-mt3608", title="MT3608 DC-DC 2A Step Up Boost Converter Module", description="Dimensi: 37mm x 17mm x 6mm")
    assert got["state"] == "same" and got["low"]
    assert got["note"] == "Panjang dan lebar sama. Tinggi 6 mm, di gambar 14 mm, jadi tetap muat."
    plain = judge("boost-mt3608", description="Dimensi: 37 x 17 x 14 mm")
    assert not plain["low"] and plain["note"] == "Sama dengan gambar: 37 × 17 × 14 mm."
