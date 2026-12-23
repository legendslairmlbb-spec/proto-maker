"""Pencarian lewat Apify: daftar key dengan cadangan, pembacaan hasil scraper, dan urutan toko."""

from __future__ import annotations

import json

import pytest
from stub_apify import GOOD, stub

from protomaker import config, db
from protomaker.market import apify

ROW = [{"name": "Modul MT3608", "price": 7500}]


@pytest.fixture(autouse=True)
def cepat(monkeypatch):
    """Jeda coba ulang dipendekkan supaya uji tidak menunggu sungguhan."""
    monkeypatch.setattr(apify, "PAUSES", (0.01, 0.01))


# ------------------------------------------------------------------ daftar key
def test_key_dipisah_koma_tanpa_batas_jumlah() -> None:
    many = [f"apify_api_{i:04d}" for i in range(500)]
    assert apify.parse_keys(",".join(many)) == many


def test_key_ganda_spasi_dan_baris_baru_dirapikan() -> None:
    assert apify.parse_keys(" apify_api_a ,apify_api_b,,\n apify_api_c , apify_api_a ") == ["apify_api_a", "apify_api_b", "apify_api_c"]


def test_key_boleh_dari_env(monkeypatch) -> None:
    monkeypatch.setenv("APIFY_KEYS", "apify_api_x,apify_api_y")
    assert apify.keys() == ["apify_api_x", "apify_api_y"]


# ------------------------------------------------------------------ cadangan
def test_pindah_key_saat_ditolak_atau_kredit_habis() -> None:
    keys = {"k-salah": {"bad": True}, "k-habis": {"left": 0}, "k-bagus": dict(GOOD), "k-cadangan": dict(GOOD)}
    with stub(keys, {"a/b": lambda _i: ROW}) as fake:
        assert apify.run("a/b", {"q": 1}, limit=10).rows == ROW
        assert fake.used() == ["k-salah", "k-habis", "k-bagus"]


def test_key_yang_gagal_tidak_dicoba_lagi() -> None:
    keys = {"k-salah": {"bad": True}, "k-habis": {"left": 0}, "k-bagus": dict(GOOD)}
    with stub(keys, {"a/b": lambda _i: ROW}) as fake:
        apify.run("a/b", {}, limit=10)
        apify.run("a/b", {}, limit=10)
        assert fake.used()[3:] == ["k-bagus"]


def test_ratusan_key_mati_tetap_sampai_ke_key_yang_hidup() -> None:
    keys = {f"k{i:03d}": {"left": 0} for i in range(120)} | {"k-hidup": dict(GOOD)}
    with stub(keys, {"a/b": lambda _i: ROW}) as fake:
        assert apify.run("a/b", {}, limit=10).rows == ROW
        assert len(fake.used()) == 121


def test_semua_key_gagal_menyebut_alasannya() -> None:
    with stub({"k1": {"left": 0}, "k2": {"left": 0}, "k3": {"bad": True}}, {"a/b": lambda _i: ROW}):
        with pytest.raises(apify.NoKey) as e:
            apify.run("a/b", {}, limit=10)
        assert "2 kreditnya habis" in str(e.value) and "1 ditolak" in str(e.value)
        assert not apify.ready()


def test_belum_ada_key() -> None:
    with pytest.raises(apify.NoKey, match="belum diisi"):
        apify.run("a/b", {}, limit=10)


def test_kredit_habis_di_tengah_jalan_dilanjutkan_key_lain() -> None:
    turn = iter([{"status": "FAILED", "text": "Monthly usage limit exceeded"}, {"rows": ROW}])
    with stub({"k1": dict(GOOD), "k2": dict(GOOD)}, {"a/b": lambda _i: next(turn)}) as fake:
        fake.keys["k1"]["left"] = 0.001                         # hampir habis: scraper mulai, lalu dihentikan Apify
        assert apify.run("a/b", {}, limit=10).rows == ROW
        assert fake.used() == ["k1", "k2"]


def test_terlalu_sering_ditunggu_dulu_lalu_dilanjutkan_key_yang_sama() -> None:
    with stub({"k1": {**GOOD, "error": (429, "rate-limit-exceeded"), "times": 1}, "k2": dict(GOOD)}, {"a/b": lambda _i: ROW}) as fake:
        assert apify.run("a/b", {}, limit=10).rows == ROW
        assert fake.used() == ["k1", "k1"]


def test_key_yang_penuh_dilewati_sebentar_saja() -> None:
    with stub({"k1": {**GOOD, "error": (402, "actor-memory-limit-exceeded")}, "k2": dict(GOOD)}, {"a/b": lambda _i: ROW}) as fake:
        assert apify.run("a/b", {}, limit=10).key_hint.endswith("k2")
        state = next(s for s in apify.status() if s["hint"].endswith("k1"))
        assert state["state"] == "busy" and state["until"] - db.now() < 120
        assert fake.used()[-1] == "k2"


# ------------------------------------------------------------------ galat milik scraper, bukan milik key
def test_scraper_yang_hilang_tidak_menyalahkan_key() -> None:
    with stub({"k1": dict(GOOD), "k2": dict(GOOD)}, {}):
        with pytest.raises(apify.ActorError, match="tidak ditemukan"):
            apify.run("a/hilang", {}, limit=10)
        assert apify.ready() and all(s["state"] == "ok" for s in apify.status())


def test_scraper_gagal_menampilkan_pesannya() -> None:
    with stub({"k1": dict(GOOD)}, {"a/b": lambda _i: {"status": "FAILED", "text": "Blocked by target"}}):
        with pytest.raises(apify.ActorError, match="Blocked by target"):
            apify.run("a/b", {}, limit=10)


def test_hasil_sebagian_tetap_dipakai() -> None:
    with stub({"k1": dict(GOOD)}, {"a/b": lambda _i: {"status": "TIMED-OUT", "rows": ROW}}):
        assert apify.run("a/b", {}, limit=10).rows == ROW


def test_batas_biaya_terlalu_kecil_diulang_tanpa_batas() -> None:
    def actor(_i):
        return ROW
    with stub({"k1": dict(GOOD)}, {"a/b": actor}) as fake:
        real = fake.answer

        def picky(method, path, query, key, body):
            if path.endswith("/runs") and "maxTotalChargeUsd" in query:
                return 400, {"error": {"type": "max-total-charge-usd-below-minimum", "message": "x"}}
            return real(method, path, query, key, body)
        fake.answer = picky
        assert apify.run("a/b", {}, limit=10).rows == ROW


def test_menunggu_sampai_scraper_selesai() -> None:
    with stub({"k1": dict(GOOD)}, {"a/b": lambda _i: ROW}) as fake:
        fake.polls = 3
        assert apify.run("a/b", {}, limit=10).rows == ROW


def test_bisa_dihentikan() -> None:
    with stub({"k1": dict(GOOD)}, {"a/b": lambda _i: ROW}) as fake:
        fake.polls = 10**6
        with pytest.raises(apify.Stopped):
            apify.run("a/b", {}, limit=10, stop=lambda: True)
        assert fake.runs["run1"]["aborted"]


# ------------------------------------------------------------------ periksa key dan kerahasiaannya
def test_periksa_semua_key() -> None:
    with stub({"k1": {"left": 3.2, "name": "akun-uji"}, "k2": {"left": 0}, "k3": {"bad": True}}, {}):
        got = apify.check()
        assert [s["state"] for s in got] == ["ok", "empty", "bad"]
        assert got[0]["name"] == "akun-uji" and round(got[0]["left"], 2) == 3.2


def test_periksa_ulang_menghidupkan_key_yang_sudah_diisi_lagi() -> None:
    with stub({"k1": {"left": 0}}, {"a/b": lambda _i: ROW}) as fake:
        with pytest.raises(apify.NoKey):
            apify.run("a/b", {}, limit=10)
        fake.keys["k1"]["left"] = 5.0
        apify.check()
        assert apify.run("a/b", {}, limit=10).rows == ROW


def test_key_tidak_pernah_bocor() -> None:
    secret = "apify_api_SANGATRAHASIA1234"
    with stub({secret: {"left": 0}}, {"a/b": lambda _i: ROW}) as fake:
        with pytest.raises(apify.NoKey) as e:
            apify.run("a/b", {}, limit=10)
        shown = str(e.value) + json.dumps(apify.status()) + json.dumps(db.get_meta("apify"))
        assert "SANGATRAHASIA" not in shown
        assert all(secret not in c["url"] for c in fake.calls), "key harus lewat header, bukan alamat"


def test_env_tidak_mengubah_nilai_bawaan(monkeypatch) -> None:
    monkeypatch.setenv("APIFY_KEYS", "apify_api_x")
    monkeypatch.setenv("LLM_API_KEY", "kunci-env")
    config.settings()
    assert config.DEFAULTS["apify"]["keys"] == "" and config.DEFAULTS["llm"]["api_key"] == ""
