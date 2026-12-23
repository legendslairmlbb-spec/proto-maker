"""Satu putaran penuh: cari di toko, pilih, periksa ukuran dan bentuk barang terpilih, lalu ganti kalau tidak sama."""

from __future__ import annotations

import io
import json
import time

import pytest
from PIL import Image
from stub_apify import GOOD, stub
from stub_llm import stub as llm_stub

from protomaker import db, hunt, project
from protomaker.market import apify, jobs, photo, runner, shops, store
from protomaker.project import ProjectError
from protomaker.registry import measures, registry

IDEA = "Kipas angin meja kecil tenaga surya yang bisa dicas, kuat 5 jam, maksimal 22 cm, budget 300 ribu, casing cetak 3D"
IMG = "https://down-id.img.susercontent.com/file/"
TITLES = {
    "charger-tp4056-c": "Modul Charger TP4056 Type C Proteksi 1A 18650", "boost-mt3608": "Modul Step Up MT3608 2A Boost", "switch-kcd1": "Saklar Rocker Switch KCD1 On Off 2 Pin",
    "holder-18650-1": "Holder Baterai 18650 1 Slot Kabel", "cell-18650-2600": "Baterai 18650 2600mAh Original Li-ion Flat", "solar-6v-3w": "Panel Surya 6V 3WP Monocrystalline",
    "jack-dc-022k": "Soket DC Panel Mount DC-022K 5.5x2.1 Mur", "diode-1n5819": "Dioda Schottky 1N5819", "fan-80x25-5v": "Kipas DC 5V 8cm USB",
}


@pytest.fixture(autouse=True)
def kosong(clean_market, monkeypatch):
    monkeypatch.setattr(apify, "PAUSES", (0.01, 0.01))
    b = io.BytesIO()
    Image.new("RGB", (64, 64), "red").save(b, "JPEG")
    monkeypatch.setattr(photo, "fetch", lambda *_a: b.getvalue())
    with db.write() as c:
        for t in ("looks", "matches", "price_history", "listings", "jobs"):
            c.execute(f"DELETE FROM {t}")
    db.set_meta("paused", {})
    db.set_meta("bridge", {})


@pytest.fixture
def p():
    made = project.create(IDEA)
    made = project.update_spec(made["id"], {}, {})
    yield made
    hunt.stop(made["id"])
    hunt.wait(made["id"], 20)
    project.delete(made["id"])


def right_size(cid: str) -> str:
    return "\n".join(f"{ {'hole': 'Diameter ulir'}.get(m['key'], m['label']) }: {m['mm']} mm" for m in measures(registry.get(cid)))


def market(stock: dict[str, dict[str, list[dict]]]) -> dict:
    """Toko tiruan. `stock`: {toko: {komponen: [{n, title, price, text}]}}."""
    word = {registry.get(c)["keywords"][0]: c for shop in stock.values() for c in shop}
    item = {}

    def row(shop: str, cid: str, x: dict, kw: str | None) -> dict:
        title, price = x.get("title", TITLES.get(cid, registry.get(cid)["name"])), x.get("price", registry.get(cid)["price"]["idr"] or 1000)
        if shop == "shopee":
            r = {"name": title, "title": title, "price": price, "shop_id": x["n"], "item_id": 7, "url": f"https://shopee.co.id/x-i.{x['n']}.7", "image_url": f"{IMG}{x['n']}", "images": [f"{IMG}{x['n']}"], "currency": "IDR", "search_keyword": kw, "stock": 50}
        else:
            r = {"name": title, "price": price, "url": f"https://www.tokopedia.com/toko{x['n']}/barang", "shopName": f"Toko {x['n']}", "images": [f"https://images.tokopedia.net/{x['n']}"], "stock": 50, "queries": kw, "search_keyword": kw}
        item[r["url"]] = {**r, "description": x.get("text", right_size(cid))}
        return {k: v for k, v in r.items() if k != "stock"}

    def search(shop: str):
        return lambda i: [row(shop, word[q], x, q) for q in (i.get("keywords") or i.get("queries") or [i.get("keyword")]) if q in word for x in stock.get(shop, {}).get(word[q], [])]

    def detail(i: dict) -> list:
        return [item[shops.tidy("shopee" if "shopee" in u else "tokopedia", u)] for u in (i.get("productUrls") or i.get("startUrls") or [i.get("url")])] if any(i.get(k) for k in ("productUrls", "startUrls", "url")) else []

    table = {s["actor"]: (lambda _i: []) for v in shops.SHOPS.values() for s in [*v["search"], *v["detail"]]}
    table["axery/shopee-scraper"] = search("shopee")
    table["xtracto/shopee-product-detail"] = detail
    table["fatihtahta/tokopedia-scraper"] = lambda i: search("tokopedia")(i) if i.get("queries") else detail(i)
    table["shelfscan/tokopedia-scraper"] = lambda i: search("tokopedia")(i) if i.get("queries") else detail(i)
    return table


def parts(p: dict) -> list[str]:
    return [ln["component_id"] for ln in p["plan"]["lines"]]


def everything(p: dict, **override) -> dict:
    """Shopee menjual semua barang proyek ini dengan ukuran yang benar, kecuali yang ditimpa."""
    return {c: override.get(c.replace("-", "_"), [{"n": 1000 + i}]) for i, c in enumerate(parts(p))}


def yes(_s, _u, _n) -> str:
    return json.dumps({"same": "yes", "confidence": 0.9, "seen": "sesuai", "differences": [], "sizes": []})


def test_semua_ketemu_di_shopee_dan_sama_dengan_gambar(p) -> None:
    with stub({"k": dict(GOOD)}, market({"shopee": everything(p)})), llm_stub(yes, vision=True):
        hunt.start(p["id"])
        s = hunt.wait(p["id"], 60)
    assert s["state"] == "done", s
    assert s["found"] == {"shopee": len(parts(p))} and not s["missing"]
    got = hunt.report(p["id"])
    assert {f["state"] for f in got.values() if f} == {"ok"}, got


def test_barang_yang_beda_diganti_sampai_dapat_yang_sama(p) -> None:
    wrong = [{"n": 1, "price": 5000, "text": "Ukuran modul 43 x 21 x 14 mm"}, {"n": 2, "price": 6000, "text": "Ukuran modul 30 x 25 mm"}, {"n": 3, "price": 7500}]
    with stub({"k": dict(GOOD)}, market({"shopee": everything(p, boost_mt3608=wrong)})), llm_stub(yes, vision=True):
        hunt.start(p["id"])
        s = hunt.wait(p["id"], 60)
    chosen = "boost-mt3608"
    pick = store.candidates(chosen)[0]
    assert pick["price"] == 7500 and hunt.report(p["id"])[chosen]["state"] == "ok"
    swaps = [x for x in s["replaced"] if x["component_id"] == chosen]
    assert len(swaps) == 2 and "mm" in swaps[0]["why"]


def test_bentuk_yang_beda_di_foto_diganti(p) -> None:
    cid = "switch-kcd1"

    def eye(_s, user, _n):
        bad = "SERIBX" in user
        return json.dumps({"same": "no" if bad else "yes", "confidence": 0.9, "seen": "x", "differences": ["Kepalanya bulat"] if bad else [], "sizes": []})
    two = [{"n": 1, "price": 1000, "title": TITLES[cid] + " SERIBX"}, {"n": 2, "price": 3000}]
    with stub({"k": dict(GOOD)}, market({"shopee": everything(p, switch_kcd1=two)})), llm_stub(eye, vision=True):
        hunt.start(p["id"])
        s = hunt.wait(p["id"], 60)
    assert "SERIBX" not in store.candidates(cid)[0]["title"]
    assert any(x["component_id"] == cid and "Kepalanya bulat" in x["why"] for x in s["replaced"]), (s, [(r["title"], r["price"], r["flags"], r["size"]) for r in store.candidates(cid)])


def test_yang_tidak_ada_di_shopee_diambil_dari_tokopedia(p) -> None:
    shopee = everything(p)
    moved = {"switch-kcd1": shopee.pop("switch-kcd1")}
    with stub({"k": dict(GOOD)}, market({"shopee": shopee, "tokopedia": moved})), llm_stub(yes, vision=True):
        hunt.start(p["id"])
        s = hunt.wait(p["id"], 60)
    assert s["found"] == {"shopee": len(shopee), "tokopedia": 1}
    assert store.candidates("switch-kcd1")[0]["marketplace"] == "tokopedia"


def test_yang_tidak_ada_di_mana_pun_disebut(p) -> None:
    shopee = everything(p)
    shopee.pop("switch-kcd1")
    with stub({"k": dict(GOOD)}, market({"shopee": shopee})), llm_stub(yes, vision=True):
        hunt.start(p["id"])
        s = hunt.wait(p["id"], 60)
    assert s["missing"] == ["switch-kcd1"]


def test_tanpa_model_vision_ukurannya_tetap_diperiksa(p) -> None:
    with stub({"k": dict(GOOD)}, market({"shopee": everything(p)})):
        hunt.start(p["id"])
        s = hunt.wait(p["id"], 60)
    assert s["state"] == "done" and any("vision" in n.lower() for n in s["notes"])
    got = [f for f in hunt.report(p["id"]).values() if f]
    assert got and all(f["state"] == "todo" and f["todo"] == ["shape"] for f in got)


def test_foto_yang_gagal_dinilai_tidak_menghentikan_putaran(p) -> None:
    with stub({"k": dict(GOOD)}, market({"shopee": everything(p)})), llm_stub(lambda *_a: 500, vision=True):
        hunt.start(p["id"])
        s = hunt.wait(p["id"], 60)
    assert s["state"] == "done" and any("foto" in n.lower() for n in s["notes"])


def test_key_habis_di_tengah_jalan_dijelaskan(p) -> None:
    with stub({"k": {"left": 0}}, market({"shopee": everything(p)})):
        hunt.start(p["id"])
        s = hunt.wait(p["id"], 60)
    assert s["state"] == "done" and any("Key" in n or "key" in n for n in s["notes"]), s


def test_tanpa_pembaca_apa_pun_ditolak_dengan_petunjuk(p) -> None:
    with pytest.raises(ProjectError, match="Apify"):
        hunt.start(p["id"])


def test_tidak_bisa_dimulai_dua_kali_dan_bisa_dihentikan(p) -> None:
    with stub({"k": dict(GOOD)}, market({"shopee": everything(p)})) as fake:
        fake.polls = 10**6
        hunt.start(p["id"])
        with pytest.raises(ProjectError, match="sedang berjalan"):
            hunt.start(p["id"])
        time.sleep(0.3)
        hunt.stop(p["id"])
        assert hunt.wait(p["id"], 30)["state"] == "stopped"
        assert runner.idle(30) and jobs.bridge_status()["queued"] == 0


def test_putaran_yang_terputus_tidak_tampak_berjalan(p) -> None:
    db.set_meta(f"hunt:{p['id']}", {"state": "running", "text": "x"})
    assert hunt.status(p["id"])["state"] == "stopped"


def test_putaran_kedua_tidak_membayar_ulang(p) -> None:
    with stub({"k": dict(GOOD)}, market({"shopee": everything(p)})) as fake, llm_stub(yes, vision=True) as eyes:
        hunt.start(p["id"])
        hunt.wait(p["id"], 60)
        paid, looked = len(fake.used()), len(eyes)
        hunt.start(p["id"])
        assert hunt.wait(p["id"], 60)["state"] == "done"
        assert len(fake.used()) == paid and len(eyes) == looked


def test_alamat_foto_yang_kedaluwarsa_dibaca_ulang(p) -> None:
    """Halamannya baru kemarin dibaca, tetapi alamat fotonya sudah mati. Halamannya dibuka lagi supaya fotonya bisa dinilai."""
    cid = "boost-mt3608"
    with stub({"k": dict(GOOD)}, market({"shopee": everything(p)})), llm_stub(yes, vision=True):
        hunt.start(p["id"])
        hunt.wait(p["id"], 60)
        lid = store.candidates(cid)[0]["id"]
        with db.write() as c:
            c.execute("DELETE FROM looks")
            c.execute("UPDATE listings SET images=? WHERE id=?", (json.dumps([f"{IMG}lama?x-expires=1766000000&x-signature=a"]), lid))
        hunt.start(p["id"])
        hunt.wait(p["id"], 60)
    now = store.candidates(cid)[0]
    assert now["id"] == lid and "x-expires" not in now["images"][0] and now["look"]["verdict"] == "same"


def test_masa_berlaku_alamat_foto() -> None:
    soon = int(time.time())
    assert photo.expired(f"{IMG}a?x-expires={soon - 5}") and photo.expired(f"{IMG}a?lk3s=1&x-expires={soon + 60}"), "yang tinggal semenit dianggap habis"
    assert not photo.expired(f"{IMG}a?x-expires={soon + 86400}") and not photo.expired(IMG + "a") and not photo.expired(None)
