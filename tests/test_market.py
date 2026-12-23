"""Pencocokan judul, pemilihan toko, stok, dan antrean pengecekan."""

from __future__ import annotations

import json
import os
import re
import sqlite3
import subprocess
import sys
import time

import pytest
from data_labels import HOLDOUT, LABELS

from protomaker import config, db
from protomaker.market import fit, jobs, picker, store
from protomaker.market.features import extract
from protomaker.market.resolve import resolve, score
from protomaker.registry import registry

SNAP = {k: v for p in sorted(store.SNAPSHOT_DIR.glob("tokopedia-*.txt")) for k, v in store.read_snapshot(p).items()}


def judge(title: str, label: str) -> bool:
    """Benar kalau barang yang tepat diterima, varian diminta dipilih, dan barang lain ditolak."""
    found = resolve(title, registry.all(), 6)
    sure = [m for m in found if m.status == "accept" and not m.needs_variant]
    if label == "X":
        return not sure
    kind, cid = label.split(":")
    if kind == "A":
        return bool(sure) and sure[0].component_id == cid
    return not any(m.component_id == cid for m in sure)


@pytest.mark.parametrize("name,labels,least", [("utama", LABELS, 1.0), ("holdout", HOLDOUT, 1.0)])
def test_judul_dicocokkan_dengan_benar(name, labels, least) -> None:
    total, wrong = 0, []
    for key, marks in labels.items():
        assert len(marks) <= len(SNAP[key]), f"label {key} lebih banyak dari datanya"
        for item, mark in zip(SNAP[key], marks):
            total += 1
            if not judge(item["title"], mark):
                wrong.append((mark, item["title"]))
    assert total >= 38
    assert 1 - len(wrong) / total >= least, wrong


@pytest.mark.parametrize("title,key,value", [
    ("Kipas DC 12V 12cm 120x120x25mm 0.25A", "sizes", 120), ("Panel Surya 6V 6WP 270x180", "volts", 6), ("Baut M3x10 isi 100 pcs", "pack", 100),
])
def test_ciri_judul(title, key, value) -> None:
    got = getattr(extract(title), key)
    assert value in got if isinstance(got, (list, set, tuple)) else got == value


@pytest.mark.parametrize("title,cid", [
    ("Kipas DC 5V 120x120x25mm USB", "fan-120x25-12v"),           # tegangan salah
    ("Kipas DC 12V 80x80x25mm", "fan-120x25-12v"),                # ukuran salah
    ("Grill kipas 120mm besi", "fan-120x25-12v"),                 # aksesori
    ("Modul charger TP4056 micro usb tanpa proteksi", "charger-tp4056-c"),
    ("Modul charger TP4056 micro usb tanpa proteksi", "charger-tp4056-micro"),
    ("TP4056 Type C 1A Lithium Charger Board", "charger-tp4056-c"),       # proteksinya tidak disebut, padahal menyangkut keselamatan
    ("Baterai 18650 9900mAh super", "cell-18650-2600"),           # kapasitas mustahil
])
def test_barang_mirip_tidak_diterima(title, cid) -> None:
    m = score(title, registry.get(cid))
    assert m.status != "accept" or m.needs_variant, m


def test_dimensi_tidak_pernah_dari_penjual() -> None:
    """Judul boleh menyebut ukuran apa saja; ukuran komponen tetap dari registry."""
    before = {c["id"]: dict(c["dims"]) for c in registry.all()}
    store.save([{"marketplace": "tokopedia", "title": "Kipas DC 12V 120x120x99mm", "price": 20000, "url": "https://www.tokopedia.com/uji/kipas-99", "shop": "Uji"}], "uji")
    assert {c["id"]: dict(c["dims"]) for c in registry.all()} == before


def test_ongkir_digabung_per_toko(clean_market) -> None:
    lines = [{"component_id": c, "qty": 1} for c in ("fan-120x25-12v", "boost-mt3608", "charger-tp4056-c", "switch-kcd1", "holder-18650-2p")]
    free, paid = picker.choose(lines, shipping=0), picker.choose(lines, shipping=15000)
    assert len(paid["stores"]) <= len(free["stores"]), "ongkir mahal harus mengurangi jumlah toko"
    assert paid["goods"] + 15000 * len(paid["stores"]) <= free["goods"] + 15000 * len(free["stores"])
    assert all(ln["listing"] for ln in paid["lines"])
    for ln in paid["lines"]:
        shops = [(b["marketplace"], b["shop"]) for b in ln["backups"]]
        assert len(shops) == len(set(shops)) and (ln["listing"]["marketplace"], ln["listing"]["shop"]) not in shops


def test_pilihan_pengguna_menang(clean_market) -> None:
    dear = max(store.candidates("fan-120x25-12v", include_review=False), key=lambda r: r["price"])
    r = picker.choose([{"component_id": "fan-120x25-12v", "qty": 1}], locked={"fan-120x25-12v": dear["id"]})
    assert r["lines"][0]["listing"]["id"] == dear["id"]


def test_stok_dan_harga_dari_halaman_produk(clean_market) -> None:
    one = next(r for r in store.candidates("boost-mt3608") if store.usable(r))
    store.save([{"marketplace": "tokopedia", "url": one["url"], "title": one["title"], "price": 9999, "stock": 0, "shop": one["shop"]}], detail=True)
    now = next(r for r in store.candidates("boost-mt3608") if r["id"] == one["id"])
    assert now["price"] == 9999 and now["stock"] == 0 and not store.usable(now)
    assert len(db.rows("SELECT * FROM price_history WHERE listing_id=?", (one["id"],))) >= 2, "riwayat harga harus bertambah"
    # Hasil pencarian berikutnya tidak menyebut stok, jadi stok pasti tadi tidak boleh hilang.
    store.save([{"marketplace": "tokopedia", "url": one["url"], "title": one["title"], "price": 9999, "shop": one["shop"]}], "mt3608")
    assert next(r for r in store.candidates("boost-mt3608") if r["id"] == one["id"])["stock"] == 0


def test_minimum_beli_dan_isi_paket(clean_market) -> None:
    store.save([{"marketplace": "tokopedia", "url": "https://www.tokopedia.com/uji/baut", "title": "Baut M3x10 JP + mur isi 50 pcs", "price": 5000, "stock": 9, "min_order": 2, "shop": "Uji"}], detail=True)
    r = next(x for x in store.candidates("screw-m3x10") if x["url"].endswith("uji/baut"))
    assert r["pack"] == 50 and store.packs_for(r, 4) == 2 and store.cost_for(r, 4) == 10000 and store.cost_for(r, 120) == 15000


def test_keputusan_manusia_tidak_ditimpa(clean_market) -> None:
    r = next(x for x in store.candidates("holder-18650-2p") if x["match_status"] == "review")
    store.decide(r["id"], "holder-18650-2p", True)
    store.rematch_all()
    again = next(x for x in store.candidates("holder-18650-2p") if x["id"] == r["id"])
    assert again["match_status"] == "accept" and again["method"] == "user"


@pytest.mark.parametrize("bad", [
    {"marketplace": "lain", "url": "https://www.tokopedia.com/a/b", "title": "x"}, {"marketplace": "tokopedia", "url": "http://www.tokopedia.com/a/b", "title": "x"},
    {"marketplace": "tokopedia", "url": "https://jahat.example/tokopedia.com", "title": "x"}, {"marketplace": "tokopedia", "url": "https://jahat.example/?u=tokopedia.com/a", "title": "x"},
    {"marketplace": "shopee", "url": "javascript:alert(1)//shopee.co.id/", "title": "x"}, {"marketplace": "shopee", "url": "https://shopee.co.id/a", "title": ""},
])
def test_data_toko_yang_aneh_dibuang(bad) -> None:
    assert store.save([bad])["saved"] == 0


def test_antrean_berhenti_saat_toko_minta_login(clean_market) -> None:
    assert jobs.enqueue("search", "shopee", "kipas dc") == "queued"
    assert jobs.enqueue("search", "shopee", "kipas dc") == "duplicate"
    assert jobs.enqueue("search", "tokopedia", "kipas dc") == "queued"
    first = jobs.next_job("1.0")["job"]
    other = jobs.next_job("1.0")["job"]
    shopee = first if first["marketplace"] == "shopee" else other
    assert jobs.finish(shopee["id"], {"blocked": "login"})["status"] == "blocked"
    jobs.enqueue("search", "shopee", "mt3608")
    assert jobs.next_job()["job"] is None, "toko yang tertahan tidak boleh dibuka lagi"
    jobs.resume("shopee")
    assert {jobs.next_job()["job"]["marketplace"] for _ in range(2)} == {"shopee"}


def test_cache_mencegah_pencarian_berulang(clean_market) -> None:
    jobs.enqueue("search", "tokopedia", "saklar kcd1")
    j = jobs.next_job()["job"]
    jobs.finish(j["id"], {"items": []})
    assert jobs.enqueue("search", "tokopedia", "saklar kcd1") == "cached"
    assert jobs.enqueue("search", "tokopedia", "saklar kcd1", force=True) == "queued"


def test_tugas_menggantung_dikembalikan(clean_market) -> None:
    jobs.enqueue("search", "tokopedia", "dioda")
    j = jobs.next_job()["job"]
    assert jobs.next_job()["job"] is None
    with db.write() as c:
        c.execute("UPDATE jobs SET started=started-? WHERE id=?", (jobs.STALE_RUN_S + 5, j["id"]))
    assert jobs.next_job()["job"]["id"] == j["id"]


def test_produk_hilang_ditandai_habis(clean_market) -> None:
    r = next(x for x in store.candidates("switch-kcd1") if store.usable(x))
    jobs.enqueue_stock_check([r["id"]])
    j = jobs.next_job()["job"]
    assert j["url"] == r["url"]
    jobs.finish(j["id"], {"gone": True})
    assert not store.usable(next(x for x in store.candidates("switch-kcd1") if x["id"] == r["id"]))


def test_tag_afiliasi_opsional() -> None:
    listing = {"marketplace": "tokopedia", "url": "https://www.tokopedia.com/a/b"}
    assert store.affiliate_url(listing) == listing["url"]
    config.save_settings({"market": {"affiliate": {"tokopedia": "?extParam=saya"}}})
    try:
        assert store.affiliate_url(listing) == listing["url"] + "?extParam=saya"
    finally:
        config.save_settings({"market": {"affiliate": {"tokopedia": ""}}})


def test_database_versi_lama_dilengkapi_tanpa_kehilangan_keputusan(tmp_path, monkeypatch) -> None:
    old = tmp_path / "lama.db"
    first = re.sub(r"CREATE TABLE IF NOT EXISTS looks \(.*?\n\);", "", db.SCHEMA, flags=re.S)
    assert "looks" not in first
    with sqlite3.connect(old) as c:
        c.executescript(first)
        row = "INSERT INTO listings(id, marketplace, url, title, price, description, first_seen, last_checked) VALUES(?, 'tokopedia', ?, ?, 7500, ?, 1, 1)"
        c.execute(row, (1, "https://www.tokopedia.com/a/x", "Modul Step Up MT3608 2A Boost", "Ukuran modul 43 x 21 x 14 mm"))
        c.execute(row, (2, "https://www.tokopedia.com/b/x", "Modul Step Up MT3608 2A Boost", None))
        c.execute("INSERT INTO matches VALUES(1, 'boost-mt3608', 0.9, 'accept', 'rule', '{}', 1)")
        c.execute("INSERT INTO matches VALUES(2, 'boost-mt3608', 0, 'reject', 'user', '{}', 1)")
        c.execute("INSERT INTO jobs(kind, marketplace, query, status, created) VALUES('search', 'tokopedia', 'mt3608', 'done', 1)")
    c.close()
    monkeypatch.setattr(config, "DB_PATH", old)
    assert store.upgrade() == 2 and store.upgrade() == 0, "penilaian ulang cukup sekali"
    got = store.candidates("boost-mt3608")
    assert [r["id"] for r in got] == [1]
    assert db.row("SELECT status, method FROM matches WHERE listing_id=2") == {"status": "reject", "method": "user"}, "barang yang pernah ditolak pengguna tetap ditolak"
    assert got[0]["size"]["state"] == "diff" and got[0]["images"] == []
    assert db.row("SELECT engine FROM jobs")["engine"] == "chrome"


def test_beberapa_proses_membuka_database_lama_bersamaan(tmp_path) -> None:
    """Server, perkakas, dan proses CAD bisa mulai pada detik yang sama setelah pembaruan. Semuanya harus bisa membuka database."""
    code = "import time,sys\nfrom protomaker import db\ntime.sleep(max(0, float(sys.argv[1]) - time.time()))\ndb.connect()\nwith db.write() as c:\n    c.execute(\"INSERT INTO meta VALUES(?, '1')\", (sys.argv[2],))"
    for turn in range(3):
        data = tmp_path / str(turn)
        data.mkdir()
        old = sqlite3.connect(data / config.DB_PATH.name)
        old.executescript(db.SCHEMA)                       # tabel versi pertama, tanpa kolom tambahan
        old.close()
        start = str(time.time() + 1.5)
        env = {**os.environ, "PROTOMAKER_DATA": str(data)}
        many = [subprocess.Popen([sys.executable, "-c", code, start, str(i)], cwd=config.ROOT, env=env, stderr=subprocess.PIPE, text=True) for i in range(6)]
        errors = [p.communicate(timeout=60)[1] for p in many]
        assert not any(errors), "\n".join(e.strip().splitlines()[-1] for e in errors if e.strip())
        with sqlite3.connect(data / config.DB_PATH.name) as c:
            assert {r[1] for r in c.execute("PRAGMA table_info(listings)")} >= set(db.ADDED["listings"]) and c.execute("SELECT COUNT(*) FROM meta").fetchone()[0] == 6


# ------------------------------------------------------------------ hasil periksa yang disertakan
JACK = "https://www.tokopedia.com/cncstorebandung/socket-soket-dc-mur-2-1x5-5mm-panel-mount-female-power-supply-bulat"
STEP_UP = "https://www.tokopedia.com/arttechno/mt3608-dc-dc-2a-step-up-boost-converter-module-mini-power-booster"


def item(cid: str, url: str) -> dict:
    return next(r for r in store.candidates(cid) if r["url"] == url)


def test_hasil_periksa_halaman_dan_foto_ikut_terpasang(clean_market) -> None:
    """Judul soket itu tidak menyebut modelnya. Yang menentukan fotonya: ulir besar, jadi hanya cocok untuk gambar DC-022K."""
    big, slim = item("jack-dc-022k", JACK), item("jack-dc-022b", JACK)
    assert big["look"]["verdict"] == "same" and store.usable(big, 4)
    assert slim["look"]["verdict"] == "diff" and not store.usable(slim, 4) and "11,6 mm" in slim["flags"][-1]["text"]
    up = item("boost-mt3608", STEP_UP)
    assert up["stock"] == 375 and up["min_order"] == 2 and up["size"]["low"] and up["look"]["verdict"] == "same"
    for file in store.SNAPSHOT_DIR.glob("*.json"):
        for x in store.read_checks(file)[1]:
            assert db.row("SELECT 1 AS x FROM listings WHERE url=?", (x["url"],)), f"{file.name}: {x['url']} tidak ada di hasil pencarian"
            assert all(registry.has(k["component_id"]) for k in x.get("looks", []))


def test_pembaruan_membawa_hasil_periksa_tanpa_menimpa_yang_lebih_baru(clean_market) -> None:
    jack, up = item("jack-dc-022b", JACK), item("boost-mt3608", STEP_UP)
    with db.write() as c:                                     # keadaan sebelum diperbarui
        c.execute("DELETE FROM looks")
        c.execute("UPDATE listings SET detail_checked=1, stock=5, description=NULL WHERE id=?", (jack["id"],))
        c.execute("UPDATE listings SET detail_checked=?, stock=7, description='Ukuran modul 43 x 21 x 14 mm' WHERE id=?", (db.now() + 60, up["id"]))
    fit.decide(jack["id"], "jack-dc-022b", True)
    db.set_meta("rules", 0)
    assert store.upgrade() > 0
    now = item("jack-dc-022b", JACK)
    assert now["look"]["method"] == "user" and now["look"]["verdict"] == "same", "keputusan pengguna tidak ditimpa"
    assert item("jack-dc-022k", JACK)["look"]["verdict"] == "same" and now["stock"] == 890
    assert item("boost-mt3608", STEP_UP)["stock"] == 7, "halaman yang dibaca sesudahnya tidak ditimpa data lama"


def test_ekstensi_versi_lama_ketahuan(clean_market) -> None:
    """Chrome tidak memuat ulang ekstensi sendiri. Versi lama masih jalan, tetapi tidak membaca foto produk."""
    now = json.loads((config.ROOT / "extension" / "manifest.json").read_text(encoding="utf-8"))["version"]
    assert now != "1.0.0", "kode ekstensinya berubah, jadi nomornya harus naik"
    jobs.next_job("1.0.0")
    assert jobs.bridge_status()["old"]
    jobs.next_job(now)
    assert not jobs.bridge_status()["old"]
