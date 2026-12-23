"""Pencarian berurutan: Shopee, lalu Tokopedia, lalu toko lain, baik lewat Apify maupun Chrome."""

from __future__ import annotations

import pytest
from stub_apify import GOOD, stub

from protomaker import config, db
from protomaker.market import apify, jobs, picker, runner, shops, store
from protomaker.registry import registry

BOOST, SWITCH = "boost-mt3608", "switch-kcd1"
KEY_BOOST, KEY_SWITCH = registry.get(BOOST)["keywords"][0], registry.get(SWITCH)["keywords"][0]


@pytest.fixture(autouse=True)
def kosong(monkeypatch, clean_market):
    """Mulai tanpa listing dan tanpa antrean."""
    monkeypatch.setattr(apify, "PAUSES", (0.01, 0.01))
    with db.write() as c:
        for t in ("matches", "price_history", "listings", "jobs"):
            c.execute(f"DELETE FROM {t}")
    db.set_meta("paused", {})
    db.set_meta("bridge", {})
    yield
    assert runner.idle(10), "pekerja harus berhenti sendiri"


def shopee(title="Modul Step Up MT3608 2A Boost", price=7500, n=1, word=KEY_BOOST) -> dict:
    return {"name": title, "price": price, "shop_id": 100 + n, "item_id": 900 + n, "url": f"https://shopee.co.id/barang-i.{100 + n}.{900 + n}", "search_keyword": word, "currency": "IDR"}


def toped(title="Modul Step Up MT3608 2A Boost", price=6000, n=1, word=KEY_BOOST) -> dict:
    return {"url": f"https://www.tokopedia.com/toko{n}/barang-{n}", "product_core": {"product_title": title}, "pricing_and_inventory": {"current_price": price, "stock_value": "9"}, "seller_and_platform_context": {"shop_name": f"Toko {n}"}, "source_context": {"seed_value": word}}


def lazada(title="Modul Step Up MT3608 2A Boost", price=8000) -> dict:
    return {"url": "https://www.lazada.co.id/products/pdp-i1.html", "title": title, "pricing": {"price": price, "currency": "IDR"}, "seller": {"seller_name": "L"}, "source_context": {"seed_value": KEY_BOOST}}


def all_shops(**rows) -> dict:
    """Semua scraper yang terdaftar, kosong kecuali yang disebut."""
    table = {s["actor"]: (lambda _i: []) for v in shops.SHOPS.values() for s in [*v["search"], *v["detail"]]}
    names = {"shopee": "axery/shopee-scraper", "shopee2": "xtracto/shopee-search", "tokopedia": "fatihtahta/tokopedia-scraper", "lazada": "fatihtahta/lazada-scraper"}
    return {**table, **{names[k]: (v if callable(v) else (lambda _i, v=v: v)) for k, v in rows.items()}}


def trail(cid: str) -> list[str]:
    return [r["marketplace"] for r in db.rows("SELECT marketplace FROM jobs WHERE component_id=? ORDER BY id", (cid,))]


# ------------------------------------------------------------------ urutan toko
def test_ketemu_di_shopee_tidak_mencari_ke_toko_lain() -> None:
    with stub({"k": dict(GOOD)}, all_shops(shopee=[shopee()], tokopedia=[toped()])):
        jobs.seek([BOOST])
        assert runner.idle(20)
        assert trail(BOOST) == ["shopee"]


def test_tidak_ada_di_shopee_lanjut_ke_tokopedia() -> None:
    with stub({"k": dict(GOOD)}, all_shops(tokopedia=[toped()], lazada=[lazada()])):
        jobs.seek([BOOST])
        assert runner.idle(20)
        assert trail(BOOST) == ["shopee", "tokopedia"]


def test_barang_mirip_tapi_bukan_belum_dianggap_ketemu() -> None:
    with stub({"k": dict(GOOD)}, all_shops(shopee=[shopee("Casing akrilik untuk power bank"), shopee("TP4056 + MT3608 UPS charger", n=2)], tokopedia=[toped()])):
        jobs.seek([BOOST])
        assert runner.idle(20)
        assert trail(BOOST) == ["shopee", "tokopedia"]


def test_tidak_ada_di_keduanya_baru_toko_lain() -> None:
    with stub({"k": dict(GOOD)}, all_shops(lazada=[lazada()])):
        jobs.seek([BOOST])
        assert runner.idle(20)
        assert trail(BOOST) == ["shopee", "tokopedia", "lazada"]
        assert store.availability(BOOST)["state"] == "available"


def test_semua_toko_kosong_berhenti_di_toko_terakhir() -> None:
    with stub({"k": dict(GOOD)}, all_shops()):
        jobs.seek([BOOST])
        assert runner.idle(20)
        assert trail(BOOST) == shops.order()
        assert jobs.bridge_status()["queued"] == 0


# ------------------------------------------------------------------ scraper cadangan dan pencarian gabungan
def test_scraper_kedua_dipakai_saat_yang_pertama_gagal() -> None:
    with stub({"k": dict(GOOD)}, all_shops(shopee=lambda _i: {"status": "FAILED", "text": "blocked"}, shopee2=[{**shopee(), "search_keyword": None}])) as fake:
        jobs.seek([BOOST])
        assert runner.idle(20)
        assert trail(BOOST) == ["shopee"] and fake.inputs("xtracto/shopee-search")[0]["keyword"] == KEY_BOOST


def test_beberapa_barang_dicari_dalam_satu_kali_jalan() -> None:
    rows = [shopee(), shopee("Saklar Rocker Switch KCD1 On Off 2 Pin", 1500, 5, KEY_SWITCH)]
    with stub({"k": dict(GOOD)}, all_shops(shopee=rows)) as fake:
        jobs.seek([BOOST, SWITCH])
        assert runner.idle(20)
        asked = fake.inputs("axery/shopee-scraper")
        assert len(asked) == 1 and set(asked[0]["keywords"]) == {KEY_BOOST, KEY_SWITCH}
        assert {r["query"]: r["found"] for r in db.rows("SELECT query, found FROM jobs")} == {KEY_BOOST: 1, KEY_SWITCH: 1}


def test_format_hasil_yang_berubah_dilaporkan() -> None:
    odd = [{"kolom_baru": "x", "lain": 1}]
    with stub({"k": dict(GOOD)}, all_shops(shopee=odd, shopee2=odd, tokopedia=[toped()])):
        jobs.seek([BOOST])
        assert runner.idle(20)
        first = db.row("SELECT * FROM jobs WHERE marketplace='shopee'")
        assert first["status"] == "failed" and "tidak dikenali" in first["error"] and "kolom_baru" in first["error"]
        assert trail(BOOST) == ["shopee", "tokopedia"], "toko berikutnya tetap dicoba"


# ------------------------------------------------------------------ hemat kredit
def test_hasil_yang_masih_segar_tidak_dibeli_lagi() -> None:
    with stub({"k": dict(GOOD)}, all_shops(shopee=[shopee()])) as fake:
        jobs.seek([BOOST])
        assert runner.idle(20)
        assert jobs.seek([BOOST])["cached"] == 1
        assert runner.idle(20) and len(fake.used()) == 1
        jobs.seek([BOOST], force=True)
        assert runner.idle(20) and len(fake.used()) == 2


def test_pembaruan_otomatis_tidak_memakai_kredit() -> None:
    with stub({"k": dict(GOOD)}, all_shops(shopee=[shopee()])) as fake:
        jobs.seek([BOOST])
        assert runner.idle(20)
        with db.write() as c:
            c.execute("UPDATE jobs SET finished = finished - 90000")
            c.execute("INSERT INTO projects VALUES('x','x','x','shopping',?,?,?)", (db.now(), db.now(), '{"bom": {"rows": [{"component_id": "boost-mt3608"}]}}'))
        try:
            jobs._refresh_stale(24)
            assert runner.idle(20) and len(fake.used()) == 1
            assert all(r["engine"] == "chrome" for r in db.rows("SELECT engine FROM jobs WHERE status='queued'"))
        finally:
            db.set_meta("auto_refresh_at", 0)
            with db.write() as c:
                c.execute("DELETE FROM projects WHERE id='x'")


# ------------------------------------------------------------------ key habis
def test_semua_key_habis_antrean_tertahan_lalu_lanjut_setelah_key_baru() -> None:
    with stub({"k1": {"left": 0}}, all_shops(shopee=[shopee()])) as fake:
        jobs.seek([BOOST])
        assert runner.idle(20)
        assert "kreditnya habis" in jobs.paused()["apify"]["text"]
        assert db.row("SELECT status FROM jobs")["status"] == "blocked"
        fake.keys["k2"] = dict(GOOD)
        config.save_settings({"apify": {"keys": "k1,k2"}})
        jobs.resume("apify")
        assert runner.idle(20)
        assert trail(BOOST) == ["shopee"] and not jobs.paused()
        assert store.availability(BOOST)["state"] == "available"


def test_semua_key_habis_dilanjutkan_lewat_chrome_kalau_tersambung() -> None:
    with stub({"k1": {"left": 0}}, all_shops()):
        jobs.heartbeat("1.0.0")
        jobs.seek([BOOST])
        assert runner.idle(20)
        job = jobs.next_job("1.0.0")["job"]
        assert job and job["marketplace"] == "shopee" and "shopee.co.id/search" in job["url"]


# ------------------------------------------------------------------ tanpa Apify: ekstensi Chrome memakai urutan yang sama
def test_tanpa_key_urutannya_tetap_lewat_chrome() -> None:
    jobs.seek([BOOST])
    first = jobs.next_job("1.0.0")["job"]
    assert first["marketplace"] == "shopee"
    jobs.finish(first["id"], {"items": []})
    second = jobs.next_job("1.0.0")["job"]
    assert second["marketplace"] == "tokopedia"
    jobs.finish(second["id"], {"items": []})
    assert jobs.next_job("1.0.0")["job"] is None, "toko lain butuh Apify"


def test_shopee_minta_login_tokopedia_tetap_jalan() -> None:
    jobs.seek([BOOST, SWITCH])
    first = jobs.next_job("1.0.0")["job"]
    jobs.finish(first["id"], {"blocked": "login"})
    assert "shopee" in jobs.paused()
    seen = set()
    while (j := jobs.next_job("1.0.0")["job"]):
        seen.add((j["marketplace"], db.row("SELECT component_id FROM jobs WHERE id=?", (j["id"],))["component_id"]))
        jobs.finish(j["id"], {"items": []})
    assert seen == {("tokopedia", BOOST), ("tokopedia", SWITCH)}
    jobs.resume("shopee")                                    # setelah login, Shopee dibaca juga
    left = [jobs.next_job("1.0.0")["job"]["marketplace"]]
    assert left == ["shopee"]


# ------------------------------------------------------------------ detail produk, berhenti, dan nyala ulang
def test_detail_produk_lewat_apify() -> None:
    with stub({"k": dict(GOOD)}, all_shops(shopee=[shopee()])) as fake:
        jobs.seek([BOOST])
        assert runner.idle(20)
        r = store.candidates(BOOST)[0]
        fake.actors["xtracto/shopee-product-detail"] = lambda i: [{"shop_id": 101, "item_id": 901, "title": r["title"], "price": None, "stock": 44, "description": "Ukuran 36 x 17 x 14 mm", "images": ["https://down-id.img.susercontent.com/file/a"], "shop": {"name": "Toko Boost"}}]
        jobs.enqueue_stock_check([r["id"]])
        assert runner.idle(20)
        now = store.candidates(BOOST)[0]
        assert (now["stock"], now["price"], now["shop"]) == (44, 7500, "Toko Boost") and "36 x 17" in now["description"]


def test_antrean_dihentikan_scraper_ikut_berhenti() -> None:
    with stub({"k": dict(GOOD)}, all_shops(shopee=[shopee()])) as fake:
        fake.polls = 10**6
        jobs.seek([BOOST])
        for _ in range(100):
            if fake.runs:
                break
            __import__("time").sleep(0.05)
        jobs.cancel_all()
        assert runner.idle(20)
        assert fake.runs["run1"]["aborted"] and trail(BOOST) == ["shopee"], "toko berikutnya tidak boleh dicari setelah dihentikan"


def test_server_mati_di_tengah_jalan_tugasnya_diulang() -> None:
    jobs.seek([BOOST])
    with db.write() as c:
        c.execute("UPDATE jobs SET status='running', engine='apify', started=?", (db.now(),))
    with stub({"k": dict(GOOD)}, all_shops(shopee=[shopee()])):
        runner.recover()
        assert runner.idle(20)
        assert db.row("SELECT status FROM jobs")["status"] == "done"


# ------------------------------------------------------------------ pemilihan barang mengikuti urutan toko
def _save(market: str, price: int, n: int, title="Modul Step Up MT3608 2A Boost", shop=None) -> None:
    url = {"shopee": f"https://shopee.co.id/barang-i.{100 + n}.{900 + n}", "tokopedia": f"https://www.tokopedia.com/toko{n}/barang-{n}", "lazada": f"https://www.lazada.co.id/products/pdp-i{n}.html"}[market]
    store.save([{"marketplace": market, "title": title, "price": price, "url": url, "shop": shop, "rating": 4.9, "sold": 100}], "uji")


def test_shopee_didahulukan_walau_sedikit_lebih_mahal() -> None:
    _save("tokopedia", 6000, 1), _save("shopee", 7500, 2), _save("lazada", 3500, 3)
    r = picker.choose([{"component_id": BOOST, "qty": 1}], shipping=0)["lines"][0]
    assert r["listing"]["marketplace"] == "shopee"
    assert [b["marketplace"] for b in r["backups"]] == ["tokopedia", "lazada"], "cadangan tetap memuat toko lain"
    assert store.availability(BOOST)["unit_price"] == 7500


def test_tokopedia_dipakai_kalau_shopee_tidak_layak() -> None:
    _save("tokopedia", 6000, 1), _save("tokopedia", 6200, 4), _save("tokopedia", 6400, 5), _save("shopee", 300, 2)      # harga pancingan
    assert picker.choose([{"component_id": BOOST, "qty": 1}], shipping=0)["lines"][0]["listing"]["marketplace"] == "tokopedia"


def test_ongkir_shopee_dihitung_per_toko_walau_namanya_belum_terbaca() -> None:
    """Hasil pencarian Shopee hanya memuat nomor toko."""
    _save("shopee", 7500, 2)
    store.save([{"marketplace": "shopee", "title": "Saklar Rocker Switch KCD1 On Off 2 Pin", "price": 1500, "url": "https://shopee.co.id/saklar-i.102.333", "rating": 4.9, "sold": 50}], "uji")
    got = picker.choose([{"component_id": BOOST, "qty": 1}, {"component_id": SWITCH, "qty": 1}], shipping=10000)
    assert len(got["stores"]) == 1 and got["shipping"] == 10000
