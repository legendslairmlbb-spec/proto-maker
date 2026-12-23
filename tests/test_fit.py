"""Kecocokan barang di toko dengan gambar teknik: ukuran dari teks, bentuk dari foto, dan keputusan pengguna."""

from __future__ import annotations

import io
import json

import httpx
import pytest
from PIL import Image
from stub_llm import stub

from protomaker import config, db, llm
from protomaker.market import fit, jobs, photo, picker, store
from protomaker.market.resolve import other_shape, refine_with_variants, resolve
from protomaker.registry import registry

BOOST = "boost-mt3608"
URL = "https://down-id.img.susercontent.com/file/foto1"


@pytest.fixture(autouse=True)
def kosong(clean_market, monkeypatch):
    with db.write() as c:
        for t in ("matches", "price_history", "listings", "jobs", "looks"):
            c.execute(f"DELETE FROM {t}")
    monkeypatch.setattr(photo, "fetch", lambda market, url: picture())


def picture(size=(320, 240), kind="JPEG") -> bytes:
    b = io.BytesIO()
    Image.new("RGB", size, "#1f5fa8").save(b, kind)
    return b.getvalue()


def save(n=1, price=7500, title="Modul Step Up MT3608 2A Boost", **more) -> dict:
    url = f"https://shopee.co.id/barang-i.{100 + n}.{900 + n}"
    store.save([{"marketplace": "shopee", "title": title, "price": price, "url": url, "image": URL, "rating": 4.9, "sold": 100, **more}], "uji", detail="description" in more)
    return next(r for r in store.candidates(BOOST) if r["url"] == url)


def reread(r: dict) -> dict:
    return next(x for x in store.candidates(BOOST) if x["id"] == r["id"])


def says(same="yes", confidence=0.9, differences=(), sizes=(), seen="Papan biru kecil"):
    return lambda _s, _u, _n: json.dumps({"same": same, "confidence": confidence, "seen": seen, "differences": list(differences), "sizes": list(sizes)})


# ------------------------------------------------------------------ ukuran
def test_ukuran_beda_tidak_dipilih_otomatis() -> None:
    save(1, 5000, description="Ukuran modul 43 x 21 x 14 mm"), save(2, 7500, description="Ukuran modul 36 x 17 x 14 mm")
    got = picker.choose([{"component_id": BOOST, "qty": 1}], shipping=0)["lines"][0]["listing"]
    assert got["price"] == 7500, "yang lebih murah ukurannya beda"
    bad = next(r for r in store.candidates(BOOST) if r["price"] == 5000)
    assert any(f["kind"] == "size" and "43" in f["text"] for f in bad["flags"])
    assert fit.of(registry.get(BOOST), bad)["state"] == "diff"


def test_ukuran_tidak_ditulis_tetap_boleh_tapi_belum_pasti() -> None:
    r = save()
    assert store.usable(r)
    f = fit.of(registry.get(BOOST), r)
    assert f["state"] == "todo" and f["size"]["state"] == "missing" and f["shape"]["state"] == "none"


def test_ukuran_dinilai_ulang_setelah_gambar_mengikuti_barang() -> None:
    r = save(1, description="Ukuran modul 43 x 21 x 14 mm")
    assert not store.usable(r)
    try:
        store.set_dims(BOOST, {"w": 43, "h": 21, "d": 14}, source="listing", ref="uji")
        now = reread(r)
        assert store.usable(now) and now["size"]["state"] == "same"
    finally:
        store.set_dims(BOOST, {})
    assert not store.usable(reread(r))


def test_komponen_di_luar_casing_tidak_dinilai() -> None:
    assert fit.of(registry.get("solar-6v-3w"), {"size": None, "look": None}) is None


# ------------------------------------------------------------------ bentuk dari kata-kata penjual
@pytest.mark.parametrize(("cid", "title", "variant", "odd"), [
    ("boost-mt3608", "MT3608 DC-DC Step Up Boost Module Converter USB Micro MT 3608 2A", None, True),          # judul asli, 22 Des 2026
    ("boost-mt3608", "STEP UP MODULE BOOST DC DC TYPE C MT3608 ADJUSTABLE 2A 2V-24V TO 5V-28V", None, True),   # judul asli
    ("boost-mt3608", "MT3608 Modul Booster Power Step Up DC-DC 2A", None, False),                              # judul asli
    ("boost-mt3608", "Modul Step Up MT3608 USB / Tanpa USB", "Tanpa USB", False),
    ("boost-mt3608", "Modul Step Up MT3608 2A", "Micro USB", True),
    ("sensor-dht22", "DHT22 DHT-22 High Precision Digital Humidity & Temperature Sensor PCB", None, True),     # judul asli
    ("sensor-dht22", "DHT22 AM2302 Sensor Suhu & Kelembaban – Temperature Humidity Module untuk Arduino", None, False),
    ("buzzer-5v", "Modul Buzzer Aktif 5V 3 Pin Arduino", None, True),
    ("buzzer-5v", "Buzzer Aktif 5V 12mm untuk modul Arduino", None, False),
    ("display-oled-096", "OLED 0.96 SPI 128x64 SSD1306", None, True),
    ("display-oled-096", "OLED 0.96 Inch I2C 128x64 4 Pin Biru SSD1306", None, False),
    ("speaker-40mm", "Speaker 40mm 4 ohm 3w kotak", None, True),
    ("cell-18650-2600", "Baterai 18650 2600mAh protected button top", None, True),
    ("cell-18650-2600", "RakkiPanda Baterai Rechargeable 18650 Flat Top & Button Top 2600mAh", None, False),   # judul asli, dua varian
    ("fan-120x25-12v", "Kipas 12cm 12V DC slim", None, True),
    ("fan-120x25-12v", "Fan DC 12V 12x12 cm tebal 2.5 cm bukan tipis", None, False),
])
def test_bentuk_lain_yang_disebut_penjual(cid, title, variant, odd) -> None:
    assert bool(other_shape(registry.get(cid), title, variant)) is odd


def test_barang_berbentuk_lain_dari_judulnya_tidak_dipilih_otomatis() -> None:
    save(1, 5000, "MT3608 Step Up 2A Micro USB"), save(2, 7500, "MT3608 Step Up 2A")
    assert picker.choose([{"component_id": BOOST, "qty": 1}], shipping=0)["lines"][0]["listing"]["price"] == 7500, "yang lebih murah punya port USB"
    r = next(x for x in store.candidates(BOOST) if x["price"] == 5000)
    f = fit.of(registry.get(BOOST), r)
    assert f["state"] == "diff" and f["shape"] == {**f["shape"], "state": "diff", "by": "text"} and "port USB" in f["text"]
    with stub(says("yes", 0.95), vision=True):
        photo.look(BOOST, r["id"])
    assert not store.usable(reread(r)), "kata penjual lebih pasti daripada penilaian foto"
    fit.decide(r["id"], BOOST, True)
    assert store.usable(reread(r)) and fit.of(registry.get(BOOST), reread(r))["state"] == "ok", "keputusan pengguna tetap menang"


def test_barang_yang_sudah_dipastikan_sama_tidak_kalah_oleh_selisih_kecil() -> None:
    """Hari ini barang A sudah dilihat fotonya. Besok barang B muncul Rp500 lebih murah: jangan kembali ke barang yang belum diperiksa."""
    pick = lambda: picker.choose([{"component_id": BOOST, "qty": 1}], shipping=0)["lines"][0]["listing"]["price"]      # noqa: E731
    sure = save(1, 7500)
    with stub(says(), vision=True):
        photo.look(BOOST, sure["id"])
    save(2, 7000)
    assert pick() == 7500
    save(3, 4000)
    assert pick() == 4000, "selisih yang besar tetap menang, fotonya tinggal diperiksa"


def test_varian_yang_bentuknya_sama_dipilihkan() -> None:
    names = [{"name": "MICRO USB", "selected": True, "available": True}, {"name": "BIASA", "selected": False, "available": True}]
    r = save(3, title="MT3608 STEP UP MICRO USB / BIASA", variants=names, description="Modul step up")
    assert r["variant"] == "BIASA" and store.usable(r) and any("varian lain" in i for i in r["issues"])
    r = save(4, title="MT3608 STEP UP MICRO USB / BIASA", variants=[names[0], {**names[1], "available": False}], description="Modul step up")
    assert not store.usable(r) and any(f["kind"] == "out" for f in r["flags"])


def test_jumlah_pin_papan_menentukan() -> None:
    esp = lambda title: {m.component_id: m for m in resolve(title, registry.all(), 6)}.get("mcu-esp32-devkit")      # noqa: E731
    assert esp("ESP32 ESP-32 DOIT Devkit V1 30 Pin WiFi+Bluetooth").status == "accept" and esp("ESP32 DevKit V1 WROOM-32 WiFi").status == "accept"
    assert esp("ESP32 DevKit V1 38 Pin WROOM-32").status == "reject"
    both = esp("ESP32 DevKit WROOM 30 Pin / 38 Pin")
    assert both.needs_variant and refine_with_variants(both, registry.get("mcu-esp32-devkit"), [{"name": "38 Pin", "selected": True}, {"name": "30 Pin"}]).variant == "30 Pin"
    assert all(m.status == "reject" for m in resolve("OLED 0.96 inch 128x64 SPI IIC 7pin", registry.all(), 6))


def test_lcd_harus_memakai_i2c() -> None:
    """Rangkaiannya hanya menyediakan dua kabel data, jadi LCD tanpa papan I2C tidak bisa dipasang."""
    ok = lambda title: any(m.component_id == "display-lcd1602" and m.status == "accept" for m in resolve(title, registry.all(), 6))      # noqa: E731
    assert ok("LCD 1602 I2C Hijau") and ok("LCD 16x2 IIC Backlight Biru")
    assert not ok("LCD 1602 Biru 16x2 tanpa I2C") and not ok("LCD 1602 16x2 Biru Backlight")


# ------------------------------------------------------------------ bentuk dari foto
def test_foto_dan_gambar_dikirim_ke_model_vision() -> None:
    r = save(images=[URL, URL + "b"], variants=[{"name": "MT3608", "selected": True}])
    with stub(says(), vision=True) as seen:
        got = photo.look(BOOST, r["id"])
    assert got["verdict"] == "same"
    ask = seen[-1]
    assert ask["images"] == 3, "kartu rujukan dari gambar dan dua foto produk"
    assert "36" in ask["user"] and "17" in ask["user"] and r["title"] in ask["user"]
    kinds = [p["image_url"]["url"][:15] for p in ask["body"]["messages"][1]["content"] if p["type"] == "image_url"]
    assert kinds == ["data:image/png;", "data:image/jpeg", "data:image/jpeg"], "jenis berkas gambar harus sesuai isinya"


def test_barang_yang_sering_tertukar_disebut_ke_model() -> None:
    """Judul DC-022B dan DC-022K sering sama persis, jadi model harus tahu apa yang perlu dibedakan."""
    r = save()
    with stub(says(), vision=True) as seen:
        photo.look(BOOST, r["id"])
    assert registry.get(BOOST)["alike"] in seen[-1]["user"] and "confused" in seen[-1]["user"]


def test_semua_komponen_yang_dinilai_punya_keterangan_bentuk() -> None:
    from protomaker.registry import measures
    for c in registry.all():
        if measures(c) and not c.get("custom"):
            assert c.get("look"), f"{c['id']}: bentuknya belum diterangkan"
            assert c.get("alike"), f"{c['id']}: belum ada barang yang sering tertukar"
            assert c["alike"].endswith(".") and len(c["alike"]) <= 170, c["id"]


def test_bentuk_dan_ukuran_cocok() -> None:
    r = save(description="Ukuran modul 36 x 17 x 14 mm")
    with stub(says(), vision=True):
        photo.look(BOOST, r["id"])
    f = fit.of(registry.get(BOOST), reread(r))
    assert f["state"] == "ok" and f["shape"]["by"] == "vision"


def test_ukuran_yang_lebih_rendah_tidak_disebut_sama_persis() -> None:
    r = save(description="Dimensi: 37mm x 17mm x 6mm")
    with stub(says(), vision=True):
        photo.look(BOOST, r["id"])
    f = fit.of(registry.get(BOOST), reread(r))
    assert f["state"] == "ok" and f["text"] == "Bentuknya sama. Panjang dan lebar sama. Tinggi 6 mm, di gambar 14 mm, jadi tetap muat."


def test_bentuk_beda_menyingkirkan_barang() -> None:
    r = save()
    with stub(says("no", 0.92, ["Port USB di sisi pendek", "Papan jauh lebih panjang"]), vision=True):
        photo.look(BOOST, r["id"])
    now = reread(r)
    assert not store.usable(now)
    assert any(f["kind"] == "shape" and "Port USB" in f["text"] for f in now["flags"])
    assert fit.of(registry.get(BOOST), now)["state"] == "diff"


def test_model_ragu_tidak_memutuskan_apa_pun() -> None:
    r = save()
    for reply in (says("unsure", 0.9), says("no", 0.3), says("yes", 0.2)):
        with stub(reply, vision=True):
            assert photo.look(BOOST, r["id"], again=True)["verdict"] == "unsure"
        assert store.usable(reread(r))


def test_ukuran_yang_terbaca_di_foto_ikut_dinilai() -> None:
    r = save()
    with stub(says(sizes=[{"what": "panjang", "value": 43, "unit": "mm"}, {"what": "lebar", "value": 21, "unit": "mm"}]), vision=True):
        photo.look(BOOST, r["id"])
    now = reread(r)
    assert now["size"]["state"] == "diff" and now["size"]["rows"][0]["source"] == "foto" and not store.usable(now)


def test_jawaban_model_yang_rusak_tidak_menjatuhkan() -> None:
    r = save()
    for text in ('{"same": "entah"}', '{"same":"no","confidence":"tinggi","differences":"x","sizes":{"a":1}}', '{"same":["yes"]}'):
        with stub(lambda *_a, t=text: t, vision=True):
            assert photo.look(BOOST, r["id"], again=True)["verdict"] == "unsure"
    with stub(lambda *_a: "bukan json", vision=True):
        with pytest.raises(llm.LLMError):
            photo.look(BOOST, r["id"], again=True)


def test_hasil_lama_dipakai_lagi_sampai_fotonya_berubah() -> None:
    r = save()
    with stub(says(), vision=True) as seen:
        photo.look(BOOST, r["id"])
        photo.look(BOOST, r["id"])
        assert len(seen) == 1
        save(images=["https://down-id.img.susercontent.com/file/baru"], image="https://down-id.img.susercontent.com/file/baru", description="x")
        photo.look(BOOST, r["id"])
        assert len(seen) == 2


TOPED = "https://p16-images-sign-sg.tokopedia-static.net/tos-alisg-i-aphluv4xwc-sg/img/2024/{}.jpg~tplv-white-pad-v1:{}:{}.jpeg?x-expires=1766500000&x-signature={}"


def toped(name: str, sign: str, size: int = 1600, **more) -> dict:
    url = "https://www.tokopedia.com/tokouji/step-up-mt3608"
    store.save([{"marketplace": "tokopedia", "title": "Modul Step Up MT3608 2A", "price": 7300, "url": url, "images": [TOPED.format(name, size, size, sign)], **more}], "uji", detail=True)
    return next(r for r in store.candidates(BOOST) if r["marketplace"] == "tokopedia")


def test_tanda_tangan_alamat_yang_baru_bukan_foto_baru() -> None:
    """Alamat foto Tokopedia berganti tanda tangan setiap kali halamannya dibaca. Fotonya tetap yang itu juga."""
    with stub(says(), vision=True) as seen:
        photo.look(BOOST, toped("satu", "aaa")["id"])
        photo.look(BOOST, toped("satu", "bbb", 200)["id"])
        assert len(seen) == 1, "foto yang sama tidak dinilai dan dibayar dua kali"
        photo.look(BOOST, toped("dua", "bbb")["id"])
        assert len(seen) == 2


def test_alamat_foto_yang_panjang_tidak_terpotong() -> None:
    """Tanda tangannya ada di ujung alamat. Kalau terpotong, server gambar menolak dan fotonya tidak pernah bisa diperiksa."""
    long = TOPED.format("satu", 1600, 1600, "s" * 700 + "AKHIR")
    r = toped("satu", "x", image=long, images=[long])
    assert r["image"] == long and r["images"] == [long]


def test_halaman_produk_memperbarui_alamat_foto_yang_kedaluwarsa() -> None:
    toped("satu", "lama", images=[TOPED.format(n, 1600, 1600, "lama") for n in ("satu", "dua", "tiga")])
    r = toped("satu", "baru", images=[TOPED.format(n, 1600, 1600, "baru") for n in ("satu", "dua")])
    assert len(r["images"]) == 2 and all("signature=baru" in x for x in r["images"])
    store.save([{"marketplace": "tokopedia", "title": r["title"], "price": 7300, "url": r["url"], "image": TOPED.format("satu", 200, 200, "cari")}], "uji")
    assert len(reread(r)["images"]) == 2, "hasil pencarian yang hanya punya satu foto kecil tidak menggantikan galeri"


def test_barang_yang_hanya_punya_foto_dari_hasil_pencarian() -> None:
    r = save(images=[])
    with db.write() as c:
        c.execute("UPDATE listings SET images=NULL WHERE id=?", (r["id"],))        # listing dari versi pertama aplikasi
    assert reread(r)["images"] == [URL]


def test_tanpa_foto_atau_tanpa_model() -> None:
    r = save(image=None, images=[])
    with stub(says(), vision=True):
        with pytest.raises(photo.PhotoError, match="foto"):
            photo.look(BOOST, r["id"])
    with pytest.raises(llm.LLMError):
        photo.look(BOOST, save(2)["id"])


# ------------------------------------------------------------------ keputusan pengguna selalu menang
def test_pengguna_memastikan_barangnya_sama() -> None:
    r = save(description="Ukuran modul 43 x 21 x 14 mm")
    fit.decide(r["id"], BOOST, True)
    now = reread(r)
    assert store.usable(now) and fit.of(registry.get(BOOST), now)["state"] == "ok"
    with stub(says("no", 0.99, ["beda"]), vision=True) as seen:
        photo.look(BOOST, r["id"], again=True)
        assert not seen, "keputusan pengguna tidak ditimpa model"
    assert fit.of(registry.get(BOOST), reread(r))["state"] == "ok"


def test_pengguna_menolak_barangnya() -> None:
    r = save(description="Ukuran modul 36 x 17 x 14 mm")
    fit.decide(r["id"], BOOST, False)
    assert not store.usable(reread(r)) and fit.of(registry.get(BOOST), reread(r))["state"] == "diff"
    fit.decide(r["id"], BOOST, None)
    assert store.usable(reread(r)), "keputusan bisa dibatalkan"


# ------------------------------------------------------------------ vision adapter punya pengaturan sendiri
def test_model_vision_terpisah_dari_llm_utama() -> None:
    with stub(says(), vision=False) as seen:
        url = config.settings()["llm"]["base_url"]
        config.save_settings({"llm": {"provider": "none"}, "vision": {"provider": "openai", "base_url": url, "model": "mata", "api_key": "kunci-mata"}})
        try:
            assert llm.vision_enabled() and not llm.enabled()
            photo.look(BOOST, save()["id"])
            assert seen[-1]["body"]["model"] == "mata" and seen[-1]["auth"] == "Bearer kunci-mata"
        finally:
            config.save_settings({"vision": dict(config.DEFAULTS["vision"])})


# ------------------------------------------------------------------ unduhan foto
@pytest.fixture
def asli(monkeypatch):
    """`photo.fetch` yang sebenarnya, dengan internet tiruan."""
    import importlib
    monkeypatch.undo()
    importlib.reload(photo)

    def use(handler):
        client = httpx.Client(transport=httpx.MockTransport(handler), follow_redirects=False)
        monkeypatch.setattr(photo, "_http", lambda: client)
        return photo.fetch
    return use


def test_foto_diperkecil_dan_dijadikan_jpeg(asli) -> None:
    fetch = asli(lambda _r: httpx.Response(200, content=picture((3000, 2000), "PNG"), headers={"content-type": "image/png"}))
    im = Image.open(io.BytesIO(fetch("shopee", URL + "besar")))
    assert im.format == "JPEG" and max(im.size) <= 1024


@pytest.mark.parametrize("url", ["http://down-id.img.susercontent.com/a", "https://localhost/a", "https://192.168.1.1/a", "https://susercontent.com.jahat.id/a", "file:///etc/passwd", "https://x:y@down-id.img.susercontent.com/a", "https://down-id.img.susercontent.com:8787/a"])
def test_foto_hanya_dari_server_gambar_toko(asli, url) -> None:
    fetch = asli(lambda _r: pytest.fail("tidak boleh menghubungi alamat ini"))
    with pytest.raises(photo.PhotoError):
        fetch("shopee", url)


@pytest.mark.parametrize("reply", [
    httpx.Response(302, headers={"location": "http://169.254.169.254/"}), httpx.Response(404), httpx.Response(200, content=b"<html>", headers={"content-type": "text/html"}),
    httpx.Response(200, content=b"bukan gambar", headers={"content-type": "image/jpeg"}), httpx.Response(200, content=b"x" * 9_000_000, headers={"content-type": "image/jpeg"}),
])
def test_jawaban_server_gambar_yang_aneh_ditolak(asli, reply) -> None:
    with pytest.raises(photo.PhotoError):
        asli(lambda _r: reply)("shopee", URL + "aneh")


def test_antrean_tidak_terganggu() -> None:
    assert jobs.bridge_status()["queued"] == 0
