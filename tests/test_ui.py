"""Situs dipakai seperti pengguna: dari menulis ide kipas sampai langkah rakit, di Chrome sungguhan dan server sungguhan."""

from __future__ import annotations

import json
import os
import re
import shutil
import socket
import subprocess
import sys
import time
from pathlib import Path

import httpx
import pytest

ROOT = Path(__file__).resolve().parents[1]
playwright = pytest.importorskip("playwright.sync_api")
CHROME = os.environ.get("CHROME_PATH") or shutil.which("google-chrome") or shutil.which("chromium")
pytestmark = [pytest.mark.skipif(not CHROME, reason="butuh Chrome"), pytest.mark.skipif(not (ROOT / "web/dist/index.html").exists(), reason="situs belum dibangun")]
IDEA = "Kipas angin meja portabel bertenaga surya, bisa dicas lewat USB-C, tahan 5 jam, maksimal 22 cm, budget 300 ribu, dicetak 3D"


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def until(page, js: str, arg=None, seconds: float = 15) -> None:
    """Pengganti wait_for_function, yang diblokir oleh CSP situs ini."""
    end = time.time() + seconds
    while not page.evaluate(js, arg):
        assert time.time() < end, f"tidak pernah terpenuhi: {js}"
        time.sleep(0.1)


def foto(route) -> None:
    """Foto produk tiruan. Ekor alamatnya nama komponen (lihat situs_tiruan.py)."""
    file = ROOT / "registry/gambar" / f"{route.request.url.rsplit('/', 1)[-1].split('~')[0]}.png"
    route.fulfill(path=file) if file.exists() else route.abort()


@pytest.fixture(scope="module")
def site(tmp_path_factory):
    data, port = tmp_path_factory.mktemp("situs"), free_port()
    env = {**os.environ, "PROTOMAKER_DATA": str(data), "PROTOMAKER_PORT": str(port)}
    app = subprocess.Popen([sys.executable, str(ROOT / "tests/situs_tiruan.py")], cwd=ROOT, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    url = f"http://localhost:{port}"
    with httpx.Client(trust_env=False, base_url=url, timeout=20) as c:
        for _ in range(80):
            try:
                c.get("/api/bridge/ping")
                break
            except httpx.HTTPError:
                time.sleep(0.25)
        with playwright.sync_playwright() as p:
            b = p.chromium.launch(executable_path=CHROME, args=["--no-proxy-server", "--no-sandbox", "--use-gl=swiftshader", "--enable-unsafe-swiftshader", "--ignore-gpu-blocklist"])
            page = b.new_page(viewport={"width": 1440, "height": 900})
            page.set_default_timeout(12_000)
            page.wrong = []
            page.on("pageerror", lambda e: page.wrong.append(str(e)))
            page.on("console", lambda m: page.wrong.append(m.text) if m.type == "error" else None)
            page.root, page.data = url, data
            page.route("**/*.susercontent.com/**", foto)
            yield page, c
            b.close()
    app.terminate()
    app.wait(timeout=10)


def test_kipas_dari_ide_sampai_rakit(site) -> None:
    page, api = site
    see = lambda t: page.get_by_text(t).first.wait_for()                    # noqa: E731
    press = lambda t: page.get_by_role("button", name=t).first.click()      # noqa: E731

    # 1. Ide: tombol mati sampai idenya cukup jelas, lalu Ctrl+Enter mengirim.
    page.goto(page.root + "/")
    assert page.get_by_role("button", name="Mulai rancang").is_disabled()
    page.get_by_label("Mau bikin apa?").fill("kipas")
    see("minimal 8 huruf")
    page.get_by_label("Mau bikin apa?").fill(IDEA)
    page.keyboard.press("Control+Enter")
    page.wait_for_url("**/spesifikasi")
    pid = re.search(r"/proyek/(\w+)/", page.url).group(1)
    assert page.get_by_role("button", name="Komponen", exact=True).is_disabled(), "tahap berikutnya harus terkunci"
    press("Lanjut")

    # 2. Komponen: diagram, sorotan, penggantian komponen, dan usulan hemat.
    page.wait_for_url("**/komponen")
    page.locator(".diagram svg").wait_for()
    page.locator('.block[data-ref="U1"]').hover()
    assert page.locator(".wire.dim").count() > 0, "kabel lain harus meredup"
    page.mouse.move(5, 5)
    page.get_by_text("Daftar sambungan").click()
    assert page.locator(".nets li").count() >= 6
    page.get_by_role("button", name=re.compile("^Ganti ")).first.focus()
    page.keyboard.press("Enter")
    page.locator("dialog[open]").wait_for()
    for _ in range(12):
        page.keyboard.press("Tab")
        assert page.evaluate("!!document.activeElement.closest('dialog') || document.activeElement === document.body"), "fokus tidak boleh keluar dari laci"
    page.keyboard.press("Escape")
    page.locator("dialog[open]").wait_for(state="detached")
    assert page.evaluate("document.activeElement.getAttribute('aria-label') || ''").startswith("Ganti"), "fokus harus kembali ke tombol pembuka"
    press("Cari cara lebih hemat")
    page.locator(".tips").wait_for()
    until(page, "() => !document.querySelector('.tips .skeleton')", seconds=60)

    # 3. Titik persetujuan pertama membuka mesin CAD.
    press("Setujui, buat desain 3D")
    page.wait_for_url("**/desain")
    see("Desain sedang dibuat")
    page.get_by_text(re.compile(r"Desain v1 selesai")).wait_for(timeout=150_000)
    page.locator('.viewer-stage[data-state="ready"]').wait_for(timeout=30_000)

    # 4. Model 3D: tampilan, urai, potong, pilih bagian, dan papan ketik.
    shot = lambda: page.locator(".viewer-canvas canvas").screenshot()       # noqa: E731
    time.sleep(1.3)
    first = shot()
    press("Uraikan")
    time.sleep(1.8)
    apart = shot()
    assert apart != first
    press("Rapatkan")
    page.get_by_label("Potong").check()
    time.sleep(1.8)
    assert shot() not in (first, apart)
    page.get_by_label("Potong").uncheck()
    page.locator(".viewer-canvas").focus()
    before = shot()
    for _ in range(3):
        page.keyboard.press("ArrowRight")
    time.sleep(1.3)
    assert shot() != before, "tombol panah harus memutar model"
    page.locator(".piece", has_text="Kipas").click()
    page.locator(".viewer-note", has_text="Kipas").wait_for()
    page.locator("h1").click()                                              # lepaskan fokus dari model
    page.locator(".viewer-canvas").hover()
    top = page.evaluate("document.querySelector('.sheet').scrollTop")
    page.mouse.wheel(0, 300)
    time.sleep(0.4)
    assert page.evaluate("document.querySelector('.sheet').scrollTop") > top, "roda tetikus di atas model harus tetap menggulir halaman"

    # 5. Kode desain bisa dibuka, dan kode terlarang ditolak dengan alasan.
    press("Buka kode desain")
    box = page.locator("textarea.code")
    box.wait_for()
    assert "build123d" in box.input_value()
    assert page.get_by_role("button", name="Bangun dengan kode ini").is_disabled()
    box.fill("import os\nos.remove('x')")
    press("Bangun dengan kode ini")
    page.locator(".toast.bad").wait_for()
    page.keyboard.press("Escape")

    # 6. Gambar teknik, lalu titik persetujuan kedua.
    assert page.get_by_role("button", name="Belanja", exact=True).is_disabled()
    press("Lihat gambar teknik")
    page.wait_for_url("**/gambar")
    tabs = page.locator(".paper-tabs button")
    assert tabs.count() >= 3
    tabs.nth(1).click()
    until(page, "() => document.querySelector('.paper-view img').naturalWidth > 0")
    press("Perbesar")
    see("150%")
    press(re.compile("^Setujui"))
    page.wait_for_url("**/belanja")

    # 7. Belanja: ganti listing dikunci, barang milik sendiri tidak dihitung.
    total = lambda: int(re.sub(r"\D", "", page.locator(".big").inner_text()))      # noqa: E731
    was = total()
    row = page.locator(".buy", has_text="Kipas DC 120").first
    row.get_by_label("Punya").check()
    until(page, "(t) => Number(document.querySelector('.big').textContent.replace(/\\D/g, '')) < t", was)
    row = page.locator(".buy.owned").first
    row.get_by_label("Punya").uncheck()
    until(page, "(t) => Number(document.querySelector('.big').textContent.replace(/\\D/g, '')) === t", was)
    page.locator(".buy", has_text="Kipas DC 120").first.get_by_role("button", name="Ganti").click()
    page.locator(".offers li").nth(1).wait_for()
    page.get_by_role("button", name="Pakai ini").first.click()
    page.locator(".toast", has_text="Barang dipakai").wait_for()
    locked = api.get(f"/api/projects/{pid}").json()["locked"]
    assert len(locked) == 1
    csv = page.get_by_role("link", name="Unduh CSV")
    with page.expect_download() as dl:
        csv.click()
    assert "Kipas" in Path(dl.value.path()).read_text(encoding="utf-8-sig")

    # 8. Rakit: langkah ditandai selesai dan diingat setelah halaman dimuat ulang.
    press("Buka panduan rakit")
    page.wait_for_url("**/rakit")
    press("Selesai, lanjut")
    press("Selesai, lanjut")
    page.locator(".steps .done").nth(1).wait_for()
    page.reload()
    page.locator(".steps .done").nth(1).wait_for()
    page.locator(".steps button", has_text="Sambungkan jalur daya").click()
    page.locator(".step .diagram svg").wait_for()
    assert page.locator(".wires tbody tr").count() >= 2
    wrong = [w for w in page.wrong if "400" not in w]                       # penolakan kode terlarang memang dijawab 400
    assert not wrong, wrong


def test_key_apify_lalu_cari_dan_cocokkan(site) -> None:
    page, api = site
    page.wrong.clear()
    press = lambda t: page.get_by_role("button", name=t).first.click()      # noqa: E731
    pid = api.get("/api/projects").json()[0]["id"]
    fake = json.loads((page.data / "tiruan.json").read_text(encoding="utf-8"))
    keys = [*fake["keys"], "apify_api_salah000000000000DDDD4444"]

    # Tanpa pembaca toko, tombol cari mati dan petunjuknya membawa ke tempat mengisi key.
    page.goto(f"{page.root}/proyek/{pid}/komponen")
    assert page.get_by_role("button", name="Cari dan cocokkan barang").is_disabled()
    page.locator("#cari-toko").locator("..").get_by_role("link", name="Pengaturan").click()
    page.wait_for_url("**/pengaturan#apify")

    # Key dipisah koma. Setelah disimpan langsung diperiksa, dan yang tampil hanya ekornya.
    page.get_by_label("Tambah key").fill(", ".join(keys))
    press("Simpan 4 key")
    until(page, "() => document.querySelectorAll('.keys li').length === 4 && [...document.querySelectorAll('.keys .pill')].some((x) => x.textContent === 'Tidak sah')")
    rows = page.locator(".keys li")
    assert "Kredit habis" in rows.nth(0).inner_text() and "Dipakai sekarang" in rows.nth(1).inner_text()
    assert not any(k in page.content() for k in keys), "key utuh tidak boleh ada di halaman"
    page.get_by_role("button", name="Hapus key apify_api_…4444").click()
    until(page, "() => document.querySelectorAll('.keys li').length === 3")

    # Model yang melihat foto.
    page.get_by_label("Model yang dipakai").select_option("openai")
    page.get_by_label("Alamat server foto").fill(fake["vision"])
    page.get_by_label("Nama model foto").fill("tiruan")
    eye = page.locator("#foto")
    eye.get_by_role("button", name="Simpan").click()
    eye.get_by_role("button", name="Uji dengan satu gambar").click()
    eye.get_by_text("Modelnya bisa melihat gambar").wait_for()

    # Satu putaran: Shopee dulu, sisanya Tokopedia, yang beda diganti.
    page.goto(f"{page.root}/proyek/{pid}/belanja")
    press("Cari dan cocokkan barang")
    page.get_by_role("button", name="Hentikan").wait_for()
    page.get_by_role("button", name="Cari dan cocokkan lagi").wait_for(timeout=120_000)
    told = page.locator(".result").inner_text()
    assert re.search(r"ketemu \d+ di Shopee", told) and "di Tokopedia" in told, told
    assert "Saklar KCD1 diganti" in told and "Kepalanya bulat" in told, told
    assert "Step-up MT3608 diganti" in told and "Panjang 43 mm, di gambar 37 mm" in told, told

    # Tabel di tahap gambar, lalu gambar dan foto berdampingan.
    page.locator(".tabs button", has_text="Gambar teknik").click()
    page.locator(".fits").wait_for()
    assert "Sama dengan gambar" in page.locator(".fits tr", has_text="Saklar KCD1").inner_text()
    assert "Penjual tidak menulis ukurannya" in page.locator(".fits tr", has_text="Holder").inner_text()
    page.get_by_role("button", name="Bandingkan Saklar KCD1").click()
    until(page, "() => { const p = document.querySelectorAll('.compare img[width=\"880\"]'); return p.length === 2 && [...p].every((x) => x.naturalWidth > 0); }")
    assert "Sering tertukar dengan: KCD11" in page.locator(".compare").inner_text()
    first = page.locator(".compare a").inner_text()
    press("Beda, pakai yang lain")                                          # langsung memperlihatkan pilihan berikutnya
    until(page, "(t) => document.querySelector('.compare a') && document.querySelector('.compare a').innerText !== t", first)
    press("Saya pastikan sama")
    page.locator(".fit-head", has_text="Anda sudah memastikan").wait_for()
    press(re.compile("Lihat semua pilihan"))
    page.locator(".offers li", has_text="Anda menandai barang ini berbeda").first.wait_for()
    assert page.evaluate("document.activeElement !== document.body"), "fokus tidak boleh hilang saat isi laci berganti"
    page.keyboard.press("Escape")

    # Hasil ukur mengubah gambar, jadi desainnya diminta dibuat ulang.
    page.get_by_role("button", name="Bandingkan Step-up MT3608").click()
    page.locator("dialog[open]").get_by_label("Panjang").fill("37,2")
    press("Simpan ukuran")
    page.locator(".toast", has_text="Buat ulang desain").wait_for()
    page.keyboard.press("Escape")
    page.locator(".notice", has_text="menjadi 37,2 × 17 × 14 mm").get_by_role("button", name="Buat ulang desain").wait_for()
    api.put("/api/registry/boost-mt3608/dims", json={})

    # Halaman toko menampilkan urutan, dan pencarian besar minta kepastian dengan perkiraan biayanya.
    page.get_by_role("link", name="Toko", exact=True).click()
    page.locator(".shops tbody tr").nth(4).wait_for()
    assert [x.split()[0] for x in page.locator(".shops td.id").all_inner_texts()] == ["Shopee", "Tokopedia", "Lazada", "Blibli", "AliExpress"]
    press("Perbarui semua komponen")
    assert "kredit Apify" in page.locator("dialog[open]").inner_text()
    press("Batal")
    page.locator("dialog[open]").wait_for(state="detached")
    assert not page.wrong, page.wrong


def test_versi_registry_toko_pengaturan(site) -> None:
    page, api = site
    page.wrong.clear()
    press = lambda t: page.get_by_role("button", name=t).first.click()      # noqa: E731
    pid = api.get("/api/projects").json()[0]["id"]

    # Ukuran asli disimpan lewat registry dan bisa dikembalikan.
    page.goto(page.root + "/komponen")
    page.get_by_placeholder("Cari nama atau jenis").fill("mt3608")
    page.locator(".name-btn").first.click()
    page.get_by_label("Tinggi").fill("15,5")
    press("Simpan ukuran")
    page.locator(".facts", has_text="15,5").wait_for()
    assert api.get("/api/registry/boost-mt3608").json()["dims"]["d"] == 15.5
    press("Kembalikan bawaan")
    page.locator(".facts", has_text="14 mm").wait_for()
    page.keyboard.press("Escape")
    page.get_by_placeholder("Cari nama atau jenis").fill("tidak ada yang begini")
    page.get_by_text("Tidak ada komponen yang cocok").wait_for()

    # Toko: cara memasang ekstensi, pemeriksaan manual, dan pencarian listing.
    page.get_by_role("link", name="Toko", exact=True).click()
    page.get_by_text("Cara memasang ekstensinya").wait_for()
    until(page, "() => document.activeElement.id === 'isi'")                # fokus pindah ke isi halaman baru
    page.get_by_text("Cara memasang ekstensinya").click()
    page.get_by_text("Muat yang belum dikemas").wait_for()
    count = page.locator(".offers li").count()
    press("Cocok")
    until(page, "(n) => document.querySelectorAll('.offers li').length === n - 1", count)
    page.locator(".segmented").get_by_role("button", name="Semua listing").click()
    page.get_by_placeholder("Cari judul atau nama toko").fill("panel surya")
    page.locator("td a.listing").first.wait_for()

    # Pengaturan: nilai di luar batas ditolak dengan alasan, nilai sah tersimpan.
    page.get_by_role("link", name="Pengaturan").first.click()
    field = page.get_by_label("Nosel (mm)")
    field.fill("9")
    press("Simpan")
    page.locator(".toast.bad", has_text="Nosel harus antara 0,2 dan 1,2").wait_for()
    field.fill("0,6")
    press("Simpan")
    page.locator(".toast", has_text="Pengaturan printer disimpan").wait_for()
    assert api.get("/api/settings").json()["printer"]["nozzle"] == 0.6
    field.fill("0,4")
    press("Simpan")

    # Hapus proyek minta kepastian dulu.
    page.goto(page.root + "/")
    page.locator(".project").first.wait_for()
    press(re.compile("^Hapus proyek "))
    press("Batal")
    assert api.get(f"/api/projects/{pid}").status_code == 200
    press(re.compile("^Hapus proyek "))
    page.locator("dialog[open]").get_by_role("button", name="Hapus proyek", exact=True).click()
    page.get_by_text("Belum ada proyek").wait_for()
    assert api.get(f"/api/projects/{pid}").status_code == 404
    wrong = [w for w in page.wrong if "400" not in w]                       # penolakan nilai memang dijawab 400
    assert not wrong, wrong
