"""Daftar toko, pembacaan baris hasil scraper, dan alamat produk yang seragam."""

from __future__ import annotations

import pytest
import data_apify as D

from protomaker import config
from protomaker.market import rows, shops, store


def test_shopee_lalu_tokopedia_baru_toko_lain() -> None:
    assert shops.order()[:2] == ["shopee", "tokopedia"]
    assert set(shops.order()[2:]) == {"lazada", "blibli", "aliexpress"}


def test_toko_lain_bisa_dimatikan() -> None:
    config.save_settings({"apify": {"others": ["blibli"]}})
    try:
        assert shops.order() == ["shopee", "tokopedia", "blibli"]
    finally:
        config.save_settings({"apify": dict(config.DEFAULTS["apify"])})


def test_isian_scraper_dibentuk_dari_templat() -> None:
    first, second = shops.SHOPS["shopee"]["search"]
    assert shops.fill(first, queries=["a", "b"], limit=12) == {"country": "id", "keywords": ["a", "b"], "sort": "relevancy", "maxProducts": 12}
    assert shops.fill(second, queries=["a"], limit=12)["keyword"] == "a"
    assert shops.fill(shops.SHOPS["tokopedia"]["search"][0], queries=["a"], limit=3)["limit"] == 10, "scraper ini menolak batas di bawah 10"
    assert shops.fill(shops.SHOPS["shopee"]["detail"][0], urls=["https://shopee.co.id/x-i.1.2"])["url"] == "https://shopee.co.id/x-i.1.2"


@pytest.mark.parametrize("market,row,want", [
    ("shopee", D.SHOPEE_AXERY, {"title": "Modul TP4056 Type C 1A Charger Proteksi", "price": 3500, "price_before": 5900, "sold": 12400, "rating": 4.9, "city": "Kota Bandung", "image": "https://down-id.img.susercontent.com/file/abc", "stock": None}),
    ("shopee", D.SHOPEE_XTRACTO, {"price": 14999000, "price_before": 17500000, "sold": 1200, "city": "Jakarta Barat"}),
    ("shopee", D.SHOPEE_DETAIL, {"title": "Modul MT3608 Step Up 2A", "price": 7500, "stock": 31, "shop": "RASYIDJAYA", "city": "Kota Bandung", "rating": 4.87, "url": "https://shopee.co.id/product/196846900/11089699432"}),
    ("tokopedia", D.TOKOPEDIA_FATIH, {"title": "Celana Panjang Baseball Nike", "price": 310000, "price_before": None, "stock": 11, "sold": 29, "rating": 4.8, "shop": "USMARKET.ID", "city": "Jakarta Pusat", "weight_g": 400}),
    ("tokopedia", D.TOKOPEDIA_SHELFSCAN, {"title": "Sepatu Lari", "price": 2529400, "price_before": 3000000, "stock": 8, "sold": 17, "shop": "SALOMON Indonesia", "min_order": 2, "weight_g": 1000}),
    ("lazada", D.LAZADA, {"title": "Saklar KCD1 2 Pin", "price": 1500, "shop": "Toko Saklar", "city": "Banten", "sold": 3500, "rating": 4.9, "stock": None}),
    ("blibli", D.BLIBLI, {"title": "Kipas DC 12V 12cm", "price": 15999, "price_before": 17999, "shop": "Toko Kipas", "sold": 40, "rating": 4.8}),
    ("aliexpress", D.ALIEXPRESS, {"title": "TP4056 Type-C 1A", "price": 12500, "sold": 474, "shop": "Shop1105233629 Store"}),
])
def test_baris_scraper_terbaca(market, row, want) -> None:
    got = rows.read(market, row)
    assert {k: got[k] for k in want} == want
    assert store._clean(got), "harus lolos pemeriksaan sebelum disimpan"


def test_deskripsi_memuat_spesifikasi_dan_bersih_dari_html() -> None:
    assert "Panjang Produk: 36 mm" in rows.read("shopee", D.SHOPEE_DETAIL)["description"]
    text = rows.read("lazada", D.LAZADA)["description"]
    assert "Lubang panel 19 x 13 mm" in text and "<" not in text


def test_varian_dan_ketersediaannya() -> None:
    names = lambda x: [(v["name"], v["available"]) for v in x["variants"]]      # noqa: E731
    assert names(rows.read("shopee", D.SHOPEE_DETAIL)) == [("Micro USB", True), ("Type C", False)]
    assert names(rows.read("tokopedia", D.TOKOPEDIA_SHELFSCAN)) == [("Hitam", True), ("Putih", False)]
    assert names(rows.read("lazada", D.LAZADA)) == [("Merah", True), ("Hitam", False)]


def test_semua_foto_terkumpul_tanpa_ganda() -> None:
    assert rows.read("shopee", D.SHOPEE_DETAIL)["images"] == ["https://down-id.img.susercontent.com/file/id-1", "https://down-id.img.susercontent.com/file/id-2"]
    assert rows.read("lazada", D.LAZADA)["images"] == ["https://img.lazcdn.com/a.png", "https://img.lazcdn.com/b.png"]
    assert rows.read("tokopedia", D.TOKOPEDIA_FATIH)["images"][0].startswith("https://p16-images")


def test_stok_kosong_terbaca_nol() -> None:
    assert rows.read("shopee", {**D.SHOPEE_DETAIL, "stock": None, "availability": "OutOfStock"})["stock"] == 0
    assert rows.read("lazada", {**D.LAZADA, "availability": {"in_stock": False}})["stock"] == 0
    assert rows.read("blibli", {**D.BLIBLI, "status": "OUT_OF_STOCK", "buyable": False})["stock"] == 0


def test_harga_bukan_rupiah_tidak_dipakai() -> None:
    assert rows.read("aliexpress", {**D.ALIEXPRESS, "pricing": {"sale_price": 0.99, "currency": "USD"}})["price"] is None


def test_harga_mentah_shopee_diperkecil() -> None:
    """API Shopee menulis Rp15.000 sebagai 1500000000; sebagian scraper meneruskannya apa adanya."""
    assert rows.read("shopee", {**D.SHOPEE_AXERY, "price": 1500000000})["price"] == 15000


@pytest.mark.parametrize("row,word", [(D.SHOPEE_AXERY, "tp4056 type c proteksi"), (D.TOKOPEDIA_FATIH, "baseball"), (D.LAZADA, "saklar kcd1"), (D.BLIBLI, "kipas dc 12v"), (D.ALIEXPRESS, "tp4056"), (D.SHOPEE_DETAIL, None)])
def test_kata_kunci_asal_baris(row, word) -> None:
    assert rows.seed(row) == word


@pytest.mark.parametrize("row", [{}, {"name": None, "price": "gratis"}, {"title": ["x"], "price": {"a": 1}}, {"error": "blocked"}, {"name": "x" * 5000, "price": -5, "url": "javascript:alert(1)"}])
def test_baris_rusak_tidak_menjatuhkan(row) -> None:
    got = rows.read("shopee", row)
    assert got is None or store._clean(got) is None


@pytest.mark.parametrize("market,raw,tidy", [
    ("shopee", "https://shopee.co.id/Modul-i.1.2?sp_atk=a", "https://shopee.co.id/Modul-i.1.2"),
    ("tokopedia", "https://www.tokopedia.com/toko/barang?extParam=1#x", "https://www.tokopedia.com/toko/barang"),
    ("lazada", "//www.lazada.co.id/products/pdp-i1.html?spm=1", "https://www.lazada.co.id/products/pdp-i1.html"),
    ("blibli", "/p/kipas/ps--A?ds=1", "https://www.blibli.com/p/kipas/ps--A"),
    ("aliexpress", "https://id.aliexpress.com/item/123.html?gps=1", "https://www.aliexpress.com/item/123.html"),
    ("shopee", "https://shopee.co.id.jahat.com/x-i.1.2", None),
    ("tokopedia", "https://jahat.com/tokopedia.com/x", None),
    ("lazada", "javascript:alert(1)", None),
])
def test_alamat_produk_diseragamkan(market, raw, tidy) -> None:
    assert shops.tidy(market, raw) == tidy


def test_barang_shopee_yang_sama_tidak_tercatat_dua_kali(clean_market) -> None:
    from protomaker import db
    a = {"marketplace": "shopee", "title": "Modul MT3608 step up", "price": 7500, "url": "https://shopee.co.id/Modul-MT3608-i.111.222"}
    store.save([a], "uji")
    store.save([{**a, "url": "https://shopee.co.id/product/111/222", "stock": 9}], detail=True)
    found = db.rows("SELECT url, stock FROM listings WHERE url LIKE '%222'")
    assert len(found) == 1 and found[0]["stock"] == 9
