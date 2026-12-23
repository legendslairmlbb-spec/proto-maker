"""Alur proyek di server: tahap, dua titik persetujuan, versi, penggantian saat stok habis, dan pekerjaan yang terputus."""

from __future__ import annotations

import json
import time

import pytest
from data_ideas import LAMA

from protomaker import config, db, project
from protomaker.market import fit, jobs, store
from protomaker.project import ProjectError
from protomaker.registry import registry, sizes_of

SMALL = "Bel pintu yang bunyi kalau tombol ditekan, dicetak 3D, maksimal 15 cm, dalam ruangan"


@pytest.fixture(scope="module")
def done():
    """Satu proyek kecil yang sudah sampai tahap belanja."""
    p = project.create(SMALL)
    assert p["stage"] == "spec" and not p["plan"]
    p = project.update_spec(p["id"], {}, {})
    assert p["stage"] == "components" and p["plan"]["validation"]["ok"]
    with pytest.raises(ProjectError, match="Setujui komponen"):
        project.start_design(p["id"])
    p = project.approve(p["id"], "components")
    assert p["job"]["state"] == "running"
    with pytest.raises(ProjectError, match="sedang dibuat"):
        project.update_spec(p["id"], {"budget": 5})
    p = project.wait(p["id"])
    assert p["job"]["state"] == "done", p["job"]
    assert p["stage"] == "drawings" and p["version"] == 1
    p = project.approve(p["id"], "drawings")
    assert p["stage"] == "shopping"
    return p["id"]


def test_berkas_versi_lengkap(done) -> None:
    p = project.load(done)
    f = project.folder(p, 1)
    for name in ("desain.py", "parameter.json", "komponen.json", "rangkaian.json", "verifikasi.json", "belanja.csv", "kabel.csv", "panduan-rakit.pdf", "diagram-kabel.svg", "gambar-teknik/gambar-teknik.pdf", "gambar-teknik/gambar-teknik.dxf", "gambar/cover.png"):
        assert (f / name).stat().st_size > 200, name
    assert (f / "panduan-rakit.pdf").read_bytes()[:5] == b"%PDF-"
    used = json.loads((f / "komponen.json").read_text(encoding="utf-8"))["registry"]
    assert all(v["dims"] == registry.get(k)["dims"] for k, v in used.items()), "dimensi yang dipakai harus dari registry"
    for x in p["design"]["files"]:
        assert (f / x["path"]).stat().st_size == x["bytes"]


def test_panduan_mencakup_setiap_kabel_sekali(done) -> None:
    d = project.load(done)["design"]
    in_steps = [w for s in d["guide"]["steps"] for w in s["wires"]]
    assert sorted(in_steps) == sorted(w["id"] for w in d["wires"])


def test_bom_mencakup_semua_komponen(done) -> None:
    p = project.load(done)
    rows = {r["component_id"]: r for r in p["bom"]["rows"]}
    for n in p["plan"]["circuit"]["nodes"]:
        assert n["component_id"] in rows, n
    b = p["bom"]
    assert b["total"] == b["goods_listed"] + b["goods_estimated"] + b["shipping"]
    assert b["shipping"] == b["shipping_each"] * len(b["stores"])
    assert sorted(c for s in b["stores"] for c in s["items"]) == sorted(k for k, r in rows.items() if r["listing"])


def test_barang_sendiri_dan_listing_terkunci(done) -> None:
    p = project.load(done)
    row = next(r for r in p["bom"]["rows"] if r["listing"] and r["backups"])
    other = row["backups"][0]["id"]
    q = project.shopping(done, lock=(row["component_id"], other))
    assert next(r for r in q["bom"]["rows"] if r["component_id"] == row["component_id"])["listing"]["id"] == other
    q = project.shopping(done, own=(row["component_id"], True))
    owned = next(r for r in q["bom"]["rows"] if r["component_id"] == row["component_id"])
    assert owned["owned"] and owned["cost"] == 0 and q["bom"]["total"] < p["bom"]["total"]
    with pytest.raises(ProjectError):
        project.shopping(done, lock=(row["component_id"], 10**9))
    q = project.shopping(done, lock=(row["component_id"], None), own=(row["component_id"], False))
    assert q["bom"]["total"] == p["bom"]["total"]


def test_ubah_warna_membuat_versi_baru_dan_versi_lama_bisa_dibuka(done) -> None:
    before = project.load(done)
    p = project.update_spec(done, {"corner_radius": 4})
    assert p["stage"] == "components" and not p["approved"]["components"], "spesifikasi berubah, persetujuan gugur"
    p = project.approve(done, "components")
    p = project.wait(done)
    assert p["version"] == 2 and len(p["versions"]) == 2
    assert project.folder(p, 1).exists() and project.folder(p, 2).exists()
    r = project.restore(done, 1)
    assert r["version"] == 1 and r["spec"]["corner_radius"] == before["spec"]["corner_radius"]
    with pytest.raises((ProjectError, KeyError)):
        project.restore(done, 9)


def test_batal_dan_gagal_tidak_merusak_versi_lama(done) -> None:
    now = project.load(done)["version"]
    if not project.load(done)["approved"]["components"]:
        project.approve(done, "components")
    else:
        project.start_design(done)
    p = project.cancel(done)
    assert p["job"]["state"] == "idle" and p["version"] == now and p["design"]
    bad = "def build(P):\n    raise ValueError('sengaja')\n"
    project.start_design(done, code=bad)
    p = project.wait(done)
    assert p["job"]["state"] == "failed" and "sengaja" in p["job"]["error"] and p["version"] == now and p["design"]["ok"]
    with pytest.raises(ProjectError, match="import"):
        project.start_design(done, code="import os\ndef build(P): return {}")


def test_pekerjaan_terputus_ditandai_saat_server_menyala(done) -> None:
    p = project.load(done)
    p["job"] = {"state": "running", "id": "lama", "started": time.time(), "steps": []}
    project._save(p)
    project.recover()
    p = project.load(done)
    assert p["job"]["state"] == "failed" and "Server dimatikan" in p["job"]["error"]


def sold_out(cid: str) -> None:
    with db.write() as c:
        c.execute("UPDATE listings SET stock=0 WHERE id IN (SELECT listing_id FROM matches WHERE component_id=? AND status='accept')", (cid,))


@pytest.mark.parametrize("slot", ["fan", "solar", "charger"])
def test_stok_habis_diganti_dan_rangkaian_dihitung_ulang(clean_market, slot) -> None:
    p = project.create(LAMA[0][0])
    p = project.update_spec(p["id"], {}, {})
    assert not project.attention(p)
    old = next(s["component_id"] for s in p["plan"]["slots"] if s["slot"] == slot)
    sold_out(old)
    alert = project.attention(project.load(p["id"]))
    assert alert and alert[0]["component_id"] == old and alert[0]["can_swap"]
    q = project.substitute(p["id"], old, "Stok habis di toko")
    new = next(s["component_id"] for s in q["plan"]["slots"] if s["slot"] == slot)
    assert new != old and q["plan"]["validation"]["ok"]
    swap = next(x for x in q["substitutions"] if x["slot"] == slot)
    assert (swap["from"], swap["to"], swap["source"]) == (old, new, "stock")
    assert not q["approved"]["components"], "penggantian harus disetujui lagi"
    project.delete(p["id"])


def test_pengganti_yang_tidak_cocok_ditolak_dengan_alasan(clean_market) -> None:
    """Satu-satunya step-up lain butuh masukan 3,8 V, sedangkan baterai bisa turun ke 3,3 V."""
    p = project.create(LAMA[0][0])
    p = project.update_spec(p["id"], {}, {})
    sold_out("boost-mt3608")
    with pytest.raises(ProjectError, match="tidak lolos pemeriksaan"):
        project.substitute(p["id"], "boost-mt3608", "Stok habis di toko")
    assert project.load(p["id"])["plan"]["validation"]["ok"], "rencana lama tidak boleh rusak"
    with pytest.raises(ProjectError, match="Belum ada pengganti"):
        project.substitute(p["id"], "switch-kcd1", "Stok habis di toko")
    project.delete(p["id"])


def test_penjual_habis_dulu_dicari_penjual_lain(clean_market, done) -> None:
    p = project.shopping(done)
    row = next(r for r in p["bom"]["rows"] if r["listing"] and r["backups"])
    with db.write() as c:
        c.execute("UPDATE listings SET stock=0 WHERE id=?", (row["listing"]["id"],))
    q = project.shopping(done)
    got = next(r for r in q["bom"]["rows"] if r["component_id"] == row["component_id"])
    assert got["listing"] and got["listing"]["id"] != row["listing"]["id"], "komponennya tetap, penjualnya yang diganti"


def test_pembaruan_terjadwal_mengantre_komponen_proyek_aktif(clean_market, done) -> None:
    jobs.enqueue("search", "tokopedia", "pemanasan")
    jobs.finish(jobs.next_job()["job"]["id"], {"items": []})
    db.set_meta("auto_refresh_at", 0)
    assert jobs.next_job()["job"] is None                      # antrean kosong, lalu pembaruan terjadwal mengisi antrean
    assert jobs.next_job()["job"] is not None
    config.save_settings({"market": {"auto_refresh": False}})
    try:
        jobs.cancel_all()
        db.set_meta("auto_refresh_at", 0)
        while jobs.next_job()["job"]:
            pass
        assert jobs.next_job()["job"] is None
    finally:
        config.save_settings({"market": {"auto_refresh": True}})


def test_ukuran_terukur_dipakai_desain_berikutnya(done) -> None:
    cid = next(s["component_id"] for s in project.load(done)["plan"]["slots"] if s["slot"] == "mcu")
    before = dict(registry.get(cid)["dims"])
    registry.set_measured(cid, {"w": before["w"] + 1.5, "h": before["h"], "d": before["d"]})
    try:
        assert registry.get(cid)["dims"]["w"] == before["w"] + 1.5 and registry.get(cid)["dims_source"] == "measured"
    finally:
        registry.set_measured(cid, {})
    assert registry.get(cid)["dims"] == before


def test_hapus_proyek(done) -> None:
    p = project.load(done)
    path = project.folder(p)
    assert path.exists()
    project.delete(done)
    assert not path.exists()
    with pytest.raises(KeyError):
        project.load(done)
    assert store.availability("switch-kcd1")["state"] in ("available", "review", "out", "unknown")


def test_kembaran_yang_sudah_terbukti_ditawarkan(clean_market, monkeypatch) -> None:
    """Gambar memakai DC-022B, tetapi yang fotonya sudah dipastikan sama justru DC-022K. Tawarkan menggantinya, jangan diam."""
    p = project.create(LAMA[0][0])
    try:
        p = project.update_spec(p["id"], {}, {})
        slot = next(s for s in p["plan"]["slots"] if s["component_id"] == "jack-dc-022k")
        twin = lambda q: [a for a in project.attention(q) if a["kind"] == "twin"]      # noqa: E731
        assert twin(p) == [], "komponen bawaannya sudah punya barang yang dipastikan sama"
        p = project.choose_component(p["id"], slot["slot"], "jack-dc-022b")
        got = twin(p)
        assert len(got) == 1 and got[0]["component_id"] == "jack-dc-022b" and got[0]["to"] == "jack-dc-022k" and got[0]["slot"] == slot["slot"]
        assert "DC-022K" in got[0]["text"]
        with monkeypatch.context() as m:
            m.setattr(project, "_stale", lambda _p: [{"kind": "stale"}])
            assert [x["kind"] for x in project.attention(p)] == ["twin", "stale"], "tukar komponennya dulu, supaya desainnya cukup dibuat ulang sekali"
        assert twin(project.choose_component(p["id"], got[0]["slot"], got[0]["to"])) == []
        p = project.choose_component(p["id"], slot["slot"], "jack-dc-022b")
        sure = project.picks(p)["jack-dc-022b"]["listing"]["id"]
        fit.decide(sure, "jack-dc-022b", True)
        assert twin(project.load(p["id"])) == [], "barang yang dipakai sudah dipastikan pengguna"
    finally:
        project.delete(p["id"])


def test_gambar_lama_dengan_holder_menempel_diminta_dibuat_ulang(tmp_path, monkeypatch) -> None:
    """Versi pertama aplikasi menaruh holder rata di tutup, padahal banyak yang kaki soldernya di bawah."""
    now = registry.get("holder-18650-2p")
    old = {**now, "mount": {k: v for k, v in now["mount"].items() if k != "lift"}}
    monkeypatch.setattr(project, "folder", lambda *_a: tmp_path)
    p = {"id": "x", "version": 3, "design": {"dims": {"holder-18650-2p": sizes_of(now)}}}
    (tmp_path / "komponen.json").write_text(json.dumps({"registry": {"holder-18650-2p": old}}), encoding="utf-8")
    got = project._stale(p)
    assert len(got) == 1 and "Holder 2×18650" in got[0]["text"] and "kaki solder" in got[0]["text"] and "4 mm" in got[0]["text"] and "v3" in got[0]["text"]
    (tmp_path / "komponen.json").write_text(json.dumps({"registry": {"holder-18650-2p": now}}), encoding="utf-8")
    assert project._stale(p) == []


def test_proyek_lama_mengenal_komponen_baru_setelah_diperbarui() -> None:
    """Pilihan pengganti disimpan bersama rangkaiannya. Setelah registry bertambah, proyek lama harus ikut bisa memakainya."""
    p = project.create(LAMA[0][0])
    try:
        p = project.update_spec(p["id"], {}, {})
        jack = next(s for s in p["plan"]["slots"] if s["component_id"] == "jack-dc-022k")
        jack["options"] = []
        project._save(p, touch=False)
        with pytest.raises(ProjectError, match="tidak bisa mengisi"):
            project.choose_component(p["id"], jack["slot"], "jack-dc-022b")
        project.recover()
        now = project.load(p["id"])
        assert next(s for s in now["plan"]["slots"] if s["slot"] == jack["slot"])["options"] == ["jack-dc-022b"] and now["updated"] == p["updated"]
        project.choose_component(p["id"], jack["slot"], "jack-dc-022b")
    finally:
        project.delete(p["id"])
