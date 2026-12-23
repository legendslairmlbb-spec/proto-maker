"""API lokal: pagar terhadap situs lain, jalur berkas, pesan galat, dan jembatan ekstensi."""

from __future__ import annotations

import io
import json
import zipfile

import pytest
from data_ideas import LAMA
from starlette.testclient import TestClient

from protomaker import db, project
from protomaker.api import app
from protomaker.registry import registry

BASE = "http://localhost:8787"


@pytest.fixture(scope="module")
def api():
    with TestClient(app, base_url=BASE, raise_server_exceptions=False) as c:
        yield c


@pytest.fixture(scope="module")
def built(api):
    p = api.post("/api/projects", json={"idea": "Bel pintu yang bunyi kalau tombol ditekan, dicetak 3D, maksimal 15 cm, dalam ruangan"}).json()
    api.patch(f"/api/projects/{p['id']}/spec", json={"answers": {}})
    assert api.post(f"/api/projects/{p['id']}/approve/components").status_code == 200
    project.wait(p["id"])
    yield p["id"]
    api.delete(f"/api/projects/{p['id']}")


# ------------------------------------------------------------------ pagar
@pytest.mark.parametrize("host", ["jahat.example", "localhost.jahat.example", "127.0.0.1.nip.io", "0.0.0.0:8787", "192.168.1.5:8787"])
def test_host_asing_ditolak(api, host) -> None:
    assert api.get("/api/projects", headers={"host": host}).status_code == 403


@pytest.mark.parametrize("headers", [{"origin": "https://jahat.example"}, {"origin": "null"}, {"origin": "http://localhost:9999"}, {"sec-fetch-site": "cross-site"}, {"origin": "chrome-extension://abc"}])
def test_tulis_dari_situs_lain_ditolak(api, headers) -> None:
    assert api.post("/api/projects", json={"idea": "kipas angin meja"}, headers=headers).status_code == 403
    assert api.put("/api/settings", json={"printer": {"nozzle": 0.6}}, headers=headers).status_code == 403


def test_ekstensi_hanya_boleh_lewat_jembatan(api) -> None:
    ext = {"origin": "chrome-extension://abc"}
    assert api.post("/api/bridge/next", json={"version": "1"}, headers=ext).status_code == 200
    assert api.delete("/api/projects/x", headers=ext).status_code == 403


def test_kepala_keamanan(api) -> None:
    h = api.get("/api/meta").headers
    assert "script-src 'self'" in h["content-security-policy"] and "frame-ancestors 'none'" in h["content-security-policy"]
    assert h["x-content-type-options"] == "nosniff"


# ------------------------------------------------------------------ berkas
@pytest.mark.parametrize("path", ["../../../../etc/passwd", "..%2f..%2fproto-maker.db", "%2e%2e/%2e%2e/settings.json", "/etc/passwd", "gambar/../../../proto-maker.db", "tidak-ada.txt"])
def test_berkas_di_luar_folder_versi_tidak_bisa_dibaca(api, built, path) -> None:
    r = api.get(f"/files/{built}/v1/{path}")
    assert "root:" not in r.text and (r.status_code == 404 or '<div id="root">' in r.text)      # klien menormalkan ../ sehingga bisa jatuh ke halaman situs


def test_berkas_dan_zip(api, built) -> None:
    d = api.get(f"/api/projects/{built}").json()
    base = d["files_base"]
    for f in d["design"]["files"]:
        r = api.get(base + f["path"], params={"download": True})
        assert r.status_code == 200 and len(r.content) == f["bytes"] and "attachment" in r.headers["content-disposition"]
    z = zipfile.ZipFile(io.BytesIO(api.get(f"/api/projects/{built}/zip").content))
    names = {n.split("/", 1)[1] for n in z.namelist()}
    assert {"desain.py", "panduan-rakit.pdf", "belanja.csv"} <= names and "proyek.json" not in names
    assert z.testzip() is None


def test_step_komponen(api) -> None:
    r = api.get("/api/registry/boost-mt3608/step")
    assert r.status_code == 200 and r.content[:12] == b"ISO-10303-21"


# ------------------------------------------------------------------ isian yang salah
@pytest.mark.parametrize("body,code", [({}, 422), ({"idea": "x"}, 422), ({"idea": "a" * 2001}, 422), ({"idea": 5}, 422), ({"idea": "        "}, 400)])
def test_ide_tidak_sah(api, body, code) -> None:
    assert api.post("/api/projects", json=body).status_code == code


def test_pesan_galat_bisa_dibaca(api) -> None:
    assert api.get("/api/projects/tidakada").json()["detail"] == "Proyek tidak ditemukan"
    p = api.post("/api/projects", json={"idea": LAMA[0][0]}).json()
    r = api.patch(f"/api/projects/{p['id']}/spec", json={"change": {"budget": -1}})
    assert r.status_code == 422 and "budget" in r.json()["detail"]
    assert api.post(f"/api/projects/{p['id']}/approve/drawings").status_code == 400
    assert api.post(f"/api/projects/{p['id']}/approve/lainnya").status_code == 400
    assert api.post(f"/api/projects/{p['id']}/component", json={"slot": "fan", "component_id": "tidak-ada"}).status_code in (400, 404)
    assert api.get("/api/tidak-ada").status_code == 404
    api.delete(f"/api/projects/{p['id']}")


@pytest.mark.parametrize("patch,word", [({"printer": {"nozzle": 5}}, "Nosel"), ({"printer": {"bed": [1, 2, 3]}}, "meja kerja"), ({"printer": {"bed": [200, 200]}}, "meja kerja"), ({"printer": {"material": "KAYU"}}, "PLA atau PETG"),
                                        ({"market": {"delay_s": 0}}, "Jeda"), ({"llm": {"provider": "lain"}}, "Penyedia"), ({"llm": {"base_url": "file:///etc/passwd"}}, "http")])
def test_pengaturan_di_luar_batas(api, patch, word) -> None:
    r = api.put("/api/settings", json=patch)
    assert r.status_code == 400 and word in r.json()["detail"]


def test_kunci_api_tidak_pernah_dikirim_balik(api) -> None:
    r = api.put("/api/settings", json={"llm": {"provider": "openai", "base_url": "http://localhost:1/v1", "model": "x", "api_key": "sk-rahasia"}})
    assert r.json()["llm"]["has_key"] and "sk-rahasia" not in r.text + api.get("/api/settings").text
    r = api.put("/api/settings", json={"llm": {"provider": "none", "api_key": None}})
    assert not r.json()["llm"]["has_key"]


# ------------------------------------------------------------------ komponen dan toko
def test_tambah_dan_hapus_komponen_sendiri(api) -> None:
    r = api.post("/api/registry", json={"base_id": "boost-mt3608", "name": "Step-up MT3608 versi pendek", "dims": {"w": 30, "h": 17, "d": 12}, "price": 7000})
    assert r.status_code == 200, r.text
    c = r.json()
    try:
        assert c["custom"] and c["dims"] == {"w": 30, "h": 17, "d": 12} and c["dims_source"] == "measured"
        assert registry.has(c["id"]) and c["id"] in {x["id"] for x in api.get("/api/registry").json()}
        assert api.get(f"/api/registry/{c['id']}/step").content[:12] == b"ISO-10303-21"
    finally:
        assert api.delete(f"/api/registry/{c['id']}").status_code == 200
    assert api.delete("/api/registry/boost-mt3608").status_code == 400, "komponen bawaan tidak boleh dihapus"


def test_komponen_yang_dipakai_proyek_tidak_bisa_dihapus(api) -> None:
    cid = api.post("/api/registry", json={"base_id": "buzzer-5v", "name": "Buzzer besar uji", "dims": {"w": 23, "h": 23, "d": 12}, "price": 4000}).json()["id"]
    pid = api.post("/api/projects", json={"idea": "Bel pintu yang bunyi kalau tombol ditekan, dicetak 3D"}).json()["id"]
    try:
        api.patch(f"/api/projects/{pid}/spec", json={"answers": {}})
        r = api.post(f"/api/projects/{pid}/component", json={"slot": "alarm", "component_id": cid})
        assert r.status_code == 200 and cid in {s["component_id"] for s in r.json()["plan"]["slots"]}
        no = api.delete(f"/api/registry/{cid}")
        assert no.status_code == 400 and "Masih dipakai proyek" in no.json()["detail"]
        assert api.get(f"/api/projects/{pid}").status_code == 200
    finally:
        api.delete(f"/api/projects/{pid}")
    assert api.delete(f"/api/registry/{cid}").status_code == 200


def test_pencarian_listing_aman_dari_sql(api) -> None:
    all_ = api.get("/api/market/listings").json()["total"]
    assert all_ >= 200
    assert api.get("/api/market/listings", params={"q": "' OR 1=1 --"}).json()["total"] == 0
    assert 0 < api.get("/api/market/listings", params={"q": "panel surya", "status": "accept"}).json()["total"] < all_


def test_hasil_jembatan_yang_rusak_ditolak(api) -> None:
    assert api.post("/api/bridge/result/999999", json={"items": []}).status_code == 404
    assert api.post("/api/bridge/result/1", content=b"[1]", headers={"content-type": "application/json"}).status_code == 422
    assert api.post("/api/bridge/result/1", content=b"{" * 10, headers={"content-type": "application/json"}).status_code in (400, 422)


# ------------------------------------------------------------------ key Apify
@pytest.fixture
def fake_apify(monkeypatch):
    from stub_apify import stub

    from protomaker.market import apify
    monkeypatch.setattr(apify, "PAUSES", (0.01, 0.01))
    with stub({}, {}) as fake:
        fake.keys.update({"apify_api_satuAAAA1111": {"left": 3.2, "name": "akun-uji"}, "apify_api_duaBBBB2222": {"left": 0}, "apify_api_tigaCCCC3333": {"left": 5}})
        yield fake


def test_key_apify_ditambah_dihapus_dan_tidak_pernah_dikirim_balik(api, fake_apify) -> None:
    r = api.put("/api/settings", json={"apify": {"add": "apify_api_satuAAAA1111, apify_api_duaBBBB2222,apify_api_satuAAAA1111"}})
    keys = r.json()["apify"]["keys"]
    assert [k["hint"] for k in keys] == ["apify_api_…1111", "apify_api_…2222"]
    r = api.put("/api/settings", json={"apify": {"add": "apify_api_tigaCCCC3333"}})
    assert len(r.json()["apify"]["keys"]) == 3, "key baru ditambahkan di belakang, yang lama tidak hilang"
    r = api.put("/api/settings", json={"apify": {"remove": [keys[0]["id"]]}})
    assert [k["hint"][-4:] for k in r.json()["apify"]["keys"]] == ["2222", "3333"]
    everything = r.text + api.get("/api/settings").text + api.get("/api/market").text + api.get("/api/meta").text
    assert "BBBB" not in everything and "CCCC" not in everything


def test_key_apify_diperiksa(api, fake_apify) -> None:
    api.put("/api/settings", json={"apify": {"add": "apify_api_satuAAAA1111,apify_api_duaBBBB2222,apify_api_salahDDDD4444"}})
    got = api.post("/api/apify/check").json()
    assert [k["state"] for k in got] == ["ok", "empty", "bad"] and got[0]["name"] == "akun-uji" and got[0]["active"]


@pytest.mark.parametrize("patch,word", [({"add": "bukan key!"}, "ke-1"), ({"add": "apify_api_satuAAAA1111,<script>"}, "ke-2"), ({"max_results": 500}, "Jumlah hasil"), ({"others": ["warungku"]}, "Toko")])
def test_isian_apify_yang_salah_ditolak(api, fake_apify, patch, word) -> None:
    r = api.put("/api/settings", json={"apify": patch})
    assert r.status_code == 400 and word in r.json()["detail"] and "script" not in r.json()["detail"]


def test_key_dari_env_tidak_bisa_diubah_dari_situs(api, fake_apify, monkeypatch) -> None:
    monkeypatch.setenv("APIFY_KEYS", "apify_api_satuAAAA1111")
    assert api.get("/api/settings").json()["apify"]["from_env"]
    assert api.put("/api/settings", json={"apify": {"add": "apify_api_duaBBBB2222"}}).status_code == 400


def test_kunci_vision_tidak_dikirim_balik(api) -> None:
    r = api.put("/api/settings", json={"vision": {"provider": "openai", "base_url": "http://localhost:1/v1", "model": "mata", "api_key": "sk-mata"}})
    assert r.json()["vision"]["has_key"] and r.json()["vision"]["ready"] and "sk-mata" not in r.text
    assert api.put("/api/settings", json={"vision": {"provider": "aneh"}}).status_code == 400
    r = api.put("/api/settings", json={"vision": {"provider": "llm", "model": "", "base_url": "", "api_key": None}})
    assert not r.json()["vision"]["has_key"] and not r.json()["vision"]["ready"]


# ------------------------------------------------------------------ mencari dan mencocokkan barang
def test_mencari_tanpa_pembaca_memberi_petunjuk(api) -> None:
    db.set_meta("bridge", {})
    pid = api.post("/api/projects", json={"idea": LAMA[0][0]}).json()["id"]
    api.patch(f"/api/projects/{pid}/spec", json={"answers": {}})
    r = api.post(f"/api/projects/{pid}/check", json={})
    assert r.status_code == 400 and "Apify" in r.json()["detail"]
    assert api.get(f"/api/projects/{pid}/check").json() is None
    api.delete(f"/api/projects/{pid}")


def test_kecocokan_barang_terpilih_ada_di_daftar_belanja(api, built) -> None:
    d = api.get(f"/api/projects/{built}").json()
    bought = [r for r in d["bom"]["rows"] if r["listing"]]
    shaped = [r for r in bought if d["components"][r["component_id"]]["measures"]]
    assert shaped and all(r["fit"]["state"] in ("ok", "todo", "diff") and r["fit"]["text"] for r in shaped)
    assert all(r["fit"] is None for r in bought if r not in shaped), "kabel dan baut tidak dinilai"


def test_kecocokan_sudah_terlihat_sebelum_desain_dibuat(api) -> None:
    pid = api.post("/api/projects", json={"idea": LAMA[0][0]}).json()["id"]
    d = api.patch(f"/api/projects/{pid}/spec", json={"answers": {}}).json()
    try:
        boost = d["picks"]["boost-mt3608"]
        assert not d["design"] and boost["listing"]["title"] and boost["fit"]["state"] in ("ok", "todo", "diff")
        assert "18650" in d["picks"]["cell-18650-2600"]["listing"]["title"]
        assert d["hunt"] is None
    finally:
        api.delete(f"/api/projects/{pid}")


def test_barang_bisa_dipilih_sebelum_desain_dibuat(api) -> None:
    pid = api.post("/api/projects", json={"idea": LAMA[0][0]}).json()["id"]
    d = api.patch(f"/api/projects/{pid}/spec", json={"answers": {}}).json()
    try:
        cid = "boost-mt3608"
        now = d["picks"][cid]["listing"]["id"]
        other = next(x["id"] for x in api.get(f"/api/registry/{cid}").json()["candidates"] if x["id"] != now)
        d = api.post(f"/api/projects/{pid}/shopping", json={"component_id": cid, "listing_id": other, "lock": True})
        assert d.status_code == 200, d.json()
        assert d.json()["picks"][cid]["listing"]["id"] == other and d.json()["locked"] == {cid: other}
        d = api.post(f"/api/projects/{pid}/shopping", json={"component_id": cid, "listing_id": None, "lock": False}).json()
        assert d["picks"][cid]["listing"]["id"] == now and d["locked"] == {}
    finally:
        api.delete(f"/api/projects/{pid}")


def test_barang_terkunci_yang_ditandai_beda_dilepas(api, clean_market) -> None:
    pid = api.post("/api/projects", json={"idea": LAMA[0][0]}).json()["id"]
    d = api.patch(f"/api/projects/{pid}/spec", json={"answers": {}}).json()
    try:
        cid = "boost-mt3608"
        now = d["picks"][cid]["listing"]["id"]
        other = next(x["id"] for x in api.get(f"/api/registry/{cid}").json()["candidates"] if x["id"] != now)
        api.post(f"/api/projects/{pid}/shopping", json={"component_id": cid, "listing_id": other, "lock": True})
        d = api.post(f"/api/projects/{pid}/fit", json={"component_id": cid, "listing_id": other, "action": "diff"}).json()
        assert d["locked"] == {} and d["picks"][cid]["listing"]["id"] != other
    finally:
        api.delete(f"/api/projects/{pid}")


def test_membuka_proyek_selalu_memakai_data_toko_terbaru(api, built, clean_market) -> None:
    d = api.get(f"/api/projects/{built}").json()
    row = next(r for r in d["bom"]["rows"] if r["listing"] and r["fit"] and r["listing"]["flags"] == [])
    with db.write() as c:
        c.execute("UPDATE listings SET price=price+777 WHERE id=?", (row["listing"]["id"],))
    new = next(r for r in api.get(f"/api/projects/{built}").json()["bom"]["rows"] if r["component_id"] == row["component_id"])
    assert new["listing"]["id"] != row["listing"]["id"] or new["listing"]["price"] == row["listing"]["price"] + 777
    assert api.get(f"/api/projects/{built}").json()["picks"][row["component_id"]]["listing"]["id"] == new["listing"]["id"], "barang di tahap komponen dan di daftar belanja harus sama"


def test_ringkasan_pembaca_toko(api, fake_apify) -> None:
    assert api.get("/api/market").json()["lineup"] == ["shopee", "tokopedia"], "tanpa key hanya toko yang bisa dibaca Chrome"
    api.put("/api/settings", json={"apify": {"add": "apify_api_satuAAAA1111,apify_api_salahDDDD4444"}})
    api.post("/api/apify/check")
    m = api.get("/api/market").json()
    assert m["lineup"] == ["shopee", "tokopedia", "lazada", "blibli", "aliexpress"]
    assert (m["apify"]["keys"], m["apify"]["ready"]) == (2, 1) and 0 < m["apify"]["cost"]["search"] < 0.2
    assert m["searchable"] == sum(c["class"] != "material" for c in registry.all()), "jumlah barang menentukan perkiraan biaya mencari semuanya"


def test_pengguna_memastikan_menolak_dan_menyamakan_gambar(api, built, clean_market) -> None:
    from protomaker.market import store
    cid, before = "mcu-esp32c3-mini", dict(registry.get("mcu-esp32c3-mini")["dims"])
    store.save([{"marketplace": "shopee", "title": "ESP32-C3 Super Mini Type C Development Board", "price": 32000, "url": "https://shopee.co.id/papan-i.5.6", "rating": 4.9, "sold": 500, "description": "Ukuran papan 25.5 x 18 mm"}], detail=True)
    row = lambda p: next(r for r in p["bom"]["rows"] if r["component_id"] == cid)      # noqa: E731
    lid = next(r["id"] for r in store.candidates(cid) if r["marketplace"] == "shopee")
    act = lambda what: api.post(f"/api/projects/{built}/fit", json={"component_id": cid, "listing_id": lid, "action": what})      # noqa: E731
    p = act("same").json()
    assert row(p)["listing"]["id"] == lid and row(p)["fit"]["state"] == "ok"
    p = act("diff").json()
    assert row(p)["listing"] is None or row(p)["listing"]["id"] != lid
    p = act("clear").json()
    assert row(p)["listing"] is None or row(p)["listing"]["id"] != lid, "ukurannya masih beda 3 mm dari gambar"
    try:
        p = act("adopt").json()
        assert registry.get(cid)["dims"] == {**before, "w": 25.5} and registry.get(cid)["dims_source"] == "listing"
        assert row(p)["listing"]["id"] == lid and row(p)["fit"]["size"]["state"] == "same"
        stale = [a for a in p["attention"] if a["kind"] == "stale"]
        assert stale and "25,5 × 18" in stale[0]["text"] and "22,5 × 18" in stale[0]["text"]
    finally:
        api.put(f"/api/registry/{cid}/dims", json={})
    assert not [a for a in api.get(f"/api/projects/{built}").json()["attention"] if a["kind"] == "stale"]
    assert act("tidak-ada").status_code == 422
    assert api.post(f"/api/projects/{built}/fit", json={"component_id": cid, "listing_id": 10**9, "action": "same"}).status_code == 404


def test_perubahan_ulir_terlihat_juga_pada_versi_buatan_aplikasi_lama(api, built) -> None:
    """Versi pertama aplikasi tidak mencatat ukuran yang dipakai, dan hanya menyimpan diameter lubangnya."""
    p = project.load(built)
    file, keep = project.folder(p, p["version"]) / "komponen.json", p["design"].pop("dims")
    text = file.read_text(encoding="utf-8")
    old = json.loads(text)
    assert old["registry"]["button-12mm"]["mount"].pop("thread") == 12
    stale = lambda: [a["text"] for a in api.get(f"/api/projects/{built}").json()["attention"] if a["kind"] == "stale"]      # noqa: E731
    try:
        project._save(p, touch=False)
        file.write_text(json.dumps(old), encoding="utf-8")
        assert stale() == [], "ukuran yang belum berubah tidak boleh dilaporkan"
        api.put("/api/registry/button-12mm/dims", json={"hole": 16})
        assert len(stale()) == 1 and "dari Ø12 mm menjadi Ø16 mm" in stale()[0]
    finally:
        api.put("/api/registry/button-12mm/dims", json={})
        file.write_text(text, encoding="utf-8")
        p["design"]["dims"] = keep
        project._save(p, touch=False)


def test_periksa_foto_satu_barang(api, built, clean_market, monkeypatch) -> None:
    import json as js

    from stub_llm import stub as llm_stub

    from protomaker.market import photo, store
    cid = "button-12mm"
    store.save([{"marketplace": "shopee", "title": "Push Button 12mm Panel Mount Momentary", "price": 2500, "url": "https://shopee.co.id/tombol-i.5.6", "image": "https://down-id.img.susercontent.com/file/a"}])
    lid = next(r["id"] for r in store.candidates(cid) if r["marketplace"] == "shopee")
    body = {"component_id": cid, "listing_id": lid, "action": "look"}
    assert api.post(f"/api/projects/{built}/fit", json=body).status_code == 502, "model vision belum diatur"
    monkeypatch.setattr(photo, "fetch", lambda *_a: b"\xff\xd8foto")
    with llm_stub(lambda *_a: js.dumps({"same": "yes", "confidence": 0.95, "seen": "Tombol bulat"}), vision=True):
        p = api.post(f"/api/projects/{built}/fit", json=body).json()
    fit = next(r for r in p["bom"]["rows"] if r["component_id"] == cid)["fit"]
    assert fit["shape"]["state"] == "same" and fit["shape"]["seen"] == "Tombol bulat"


def test_ukuran_ulir_bisa_diisi(api) -> None:
    try:
        r = api.put("/api/registry/jack-dc-022b/dims", json={"hole": 11}).json()
        assert r["measures"] == [{**r["measures"][0], "key": "hole", "mm": 11}]
    finally:
        assert api.put("/api/registry/jack-dc-022b/dims", json={}).json()["measures"][0]["mm"] == 7.7


def test_barang_yang_sering_tertukar_ikut_dikirim(api) -> None:
    assert "DC-022B" in api.get("/api/registry/jack-dc-022k").json()["alike"]


def test_kartu_rujukan_tersaji(api) -> None:
    assert api.get("/registry/rujukan/boost-mt3608.png").content[:4] == b"\x89PNG"
    assert api.get("/registry/rujukan/..%2ftoko.json").status_code == 404


def test_situs_dan_rute_dalam(api) -> None:
    for path in ("/", "/proyek/abc/desain", "/komponen"):
        r = api.get(path)
        assert r.status_code in (200, 503) and (r.status_code == 503 or '<div id="root">' in r.text)
    assert api.get("/assets/tidak-ada.js").status_code == 404
