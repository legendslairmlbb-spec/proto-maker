"""Uji ekstensi di Chrome sungguhan terhadap tiruan halaman toko (tanpa menyentuh situs aslinya)."""

from __future__ import annotations

import http.server
import os
import shutil
import sqlite3
import ssl
import subprocess
import sys
import threading
import time
from pathlib import Path
from urllib.parse import urlparse

import httpx
import pytest

ROOT = Path(__file__).resolve().parents[1]
FIX = Path(__file__).parent / "fixtures"
playwright = pytest.importorskip("playwright.sync_api")
CHROME = os.environ.get("CHROME_PATH") or shutil.which("google-chrome") or shutil.which("chromium")
pytestmark = pytest.mark.skipif(not CHROME or not shutil.which("openssl"), reason="butuh Chrome dan openssl")
SERVER = "http://localhost:8787"


class Fake(http.server.BaseHTTPRequestHandler):
    logged_in = False
    seen: list[str] = []

    def do_GET(self) -> None:                                  # noqa: N802
        host, path = self.headers.get("Host", ""), urlparse(self.path).path
        Fake.seen.append(host + self.path)
        if "shopee" in host:
            if path == "/search" and not Fake.logged_in:
                self.send_response(302)
                self.send_header("Location", "/verify/traffic/error?is_logged_in=false")
                self.end_headers()
                return
            body = (FIX / "shopee-search.html").read_bytes() if path == "/search" else b"<title>Shopee</title><p>Halaman Tidak Tersedia. Silakan log in.</p>"
        elif path == "/search":
            body = (FIX / "tokopedia-search.html").read_bytes()
        elif "hilang" in path:
            body = "<title>Tokopedia</title><h1>Waduh, produk tidak ditemukan</h1>".encode()
        else:
            body = (FIX / "tokopedia-product.html").read_bytes()
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *_a) -> None:
        pass


@pytest.fixture(scope="module")
def pw():
    with playwright.sync_playwright() as p:
        yield p


@pytest.fixture(scope="module")
def world(tmp_path_factory, pw):
    tmp = tmp_path_factory.mktemp("ext")
    subprocess.run(["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-keyout", str(tmp / "k.pem"), "-out", str(tmp / "c.pem"), "-days", "2", "-subj", "/CN=uji"], check=True, capture_output=True)
    fake = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Fake)
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    ctx.load_cert_chain(tmp / "c.pem", tmp / "k.pem")
    fake.socket = ctx.wrap_socket(fake.socket, server_side=True)
    threading.Thread(target=fake.serve_forever, daemon=True).start()
    env = {**os.environ, "PROTOMAKER_DATA": str(tmp / "data")}
    app = subprocess.Popen([sys.executable, "-m", "protomaker", "--diam"], cwd=ROOT, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    with httpx.Client(trust_env=False, base_url=SERVER, timeout=10) as c:
        for _ in range(60):
            try:
                c.get("/api/bridge/ping")
                break
            except httpx.HTTPError:
                time.sleep(0.25)
        c.put("/api/settings", json={"market": {"delay_s": 3, "auto_refresh": False, "max_results": 5}})
        port = fake.server_address[1]
        ext = str(ROOT / "extension")
        b = pw.chromium.launch_persistent_context(str(tmp / "profil"), executable_path=CHROME, headless=False if os.environ.get("DISPLAY") else True, args=[
            f"--disable-extensions-except={ext}", f"--load-extension={ext}", "--no-proxy-server", "--ignore-certificate-errors", "--no-sandbox",
            f"--host-resolver-rules=MAP www.tokopedia.com 127.0.0.1:{port}, MAP shopee.co.id 127.0.0.1:{port}"])
        c.db = tmp / "data" / "proto-maker.db"
        yield c, b
        b.close()
    app.terminate()
    fake.shutdown()


@pytest.fixture(scope="module")
def page_of(pw):
    """Jalankan pembaca halaman langsung terhadap tiruan halaman toko, tanpa ekstensi dan tanpa server."""
    b = pw.chromium.launch(executable_path=CHROME, args=["--no-sandbox"])
    tab = b.new_page()
    tab.route("**/*", lambda r: r.abort())

    def read(market: str, file: str, url: str) -> dict:
        tab.set_content((FIX / file).read_text(encoding="utf-8"), wait_until="domcontentloaded")
        tab.add_script_tag(path=str(ROOT / "extension" / "extractors" / f"{market}.js"))
        return tab.evaluate("([m, u]) => PMExtract[m].product(document, u)", [market, url])
    yield read
    b.close()


def test_foto_dan_deskripsi_panjang_di_halaman_tokopedia(page_of) -> None:
    got = page_of("tokopedia", "tokopedia-product.html", "https://www.tokopedia.com/tokouji/charger")
    assert [x.split("/")[-1].split("~")[0] for x in got["images"]] == ["satu.jpg", "dua.jpg"], "tanpa pengganjal, tanpa kembaran, tanpa barang lain"
    assert ":1600:1600" in got["images"][0] and got["image"] == got["images"][0], "foto utama memakai ukuran besarnya"
    assert got["description"].endswith("28 x 17 x 4 mm"), "ukuran sering ditulis di akhir deskripsi"


def test_foto_di_halaman_shopee(page_of) -> None:
    got = page_of("shopee", "shopee-product.html", "https://shopee.co.id/Modul-i.1001.2001")
    base = "https://down-id.img.susercontent.com/file/"
    assert got["images"] == [base + "id-11134207-7r98o-satu", base + "sg-11134201-22100-dua", base + "id-11134207-7r98t-tiga"], "ukuran penuh, tanpa foto ulasan dan barang lain"
    assert got["stock"] == 214 and [v["available"] for v in got["variants"]] == [True, False]


def until(fn, seconds: float = 70):
    end = time.time() + seconds
    while time.time() < end:
        v = fn()
        if v:
            return v
        time.sleep(0.5)
    raise AssertionError("tidak tercapai dalam batas waktu")


def test_search_then_product(world):
    c, b = world
    r = c.post("/api/market/check", json={"component_ids": ["charger-tp4056-c"], "marketplaces": ["tokopedia"], "force": True}).json()
    assert r["queued"] == 1
    page = b.new_page()
    page.goto(SERVER + "/api/bridge/ping")
    until(lambda: c.get("/api/market").json()["connected"])
    job = until(lambda: next((j for j in c.get("/api/market").json()["recent"] if j["kind"] == "search" and j["status"] == "done"), None))
    assert job["found"] == 3                                   # termasuk kartu yang baru muncul setelah digulir
    items = c.get("/api/market/listings", params={"q": "tp4056 proteksi toko uji"}).json()["items"]
    hit = next(i for i in items if i["shop"] == "Toko Uji")
    assert hit["price"] == 4500 and hit["buy_url"].startswith("https://www.tokopedia.com/tokouji/") and hit["match"]["component_id"] == "charger-tp4056-c"

    from protomaker import config, db                          # noqa: F401  hanya untuk memastikan modul bisa dimuat di proses uji
    got = c.get("/api/registry/charger-tp4056-c").json()["candidates"]
    assert any(x["id"] == hit["id"] for x in got)


def test_halaman_produk_membawa_stok_foto_dan_deskripsi_penuh(world):
    """Yang dibaca ekstensi harus sampai ke pencocokan: foto untuk vision adapter, deskripsi panjang untuk ukurannya."""
    c, _b = world
    hit = next(i for i in c.get("/api/market/listings", params={"q": "tp4056 proteksi toko uji"}).json()["items"] if i["shop"] == "Toko Uji")
    with sqlite3.connect(c.db) as d:
        d.execute("INSERT INTO jobs(kind, marketplace, query, status, priority, created, engine) VALUES('product', 'tokopedia', ?, 'queued', 9, ?, 'chrome')", (hit["buy_url"], time.time()))
    until(lambda: any(j["kind"] == "product" and j["status"] == "done" for j in c.get("/api/market").json()["recent"]))
    got = next(x for x in c.get("/api/registry/charger-tp4056-c").json()["candidates"] if x["id"] == hit["id"])
    assert got["stock"] == 37 and got["min_order"] == 2 and len(got["images"]) == 2 and ":1600:1600" in got["images"][0]
    assert {r["key"]: r["got"] for r in got["fit"]["size"]["rows"]} == {"w": 28, "h": 17, "d": 4} and got["fit"]["size"]["state"] == "same", got["fit"]["size"]


def test_blocked_marketplace_waits_for_user(world):
    c, _b = world
    c.post("/api/market/check", json={"component_ids": ["charger-tp4056-c"], "marketplaces": ["shopee"], "force": True})
    until(lambda: "shopee" in c.get("/api/market").json()["blocked"])
    before = len([s for s in Fake.seen if "shopee" in s and "/search" in s])
    time.sleep(8)
    assert len([s for s in Fake.seen if "shopee" in s and "/search" in s]) == before, "tidak boleh mencoba lagi sebelum pengguna melanjutkan"
    Fake.logged_in = True
    assert c.post("/api/market/resume/shopee").json()["blocked"] == {}
    until(lambda: any(j["marketplace"] == "shopee" and j["status"] == "done" for j in c.get("/api/market").json()["recent"]))
    items = c.get("/api/market/listings", params={"marketplace": "shopee"}).json()["items"]
    assert {i["price"] for i in items} == {3900, 12500}
    assert next(i for i in items if i["price"] == 3900)["match"]["component_id"] == "charger-tp4056-c"
