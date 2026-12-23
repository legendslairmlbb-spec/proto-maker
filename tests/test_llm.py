"""Jalur LLM diuji dengan server tiruan: jawaban benar, jawaban ngawur, dan server mati."""

from __future__ import annotations

import json

import pytest
from data_ideas import LAMA
from stub_llm import stub

from protomaker import config, llm
from protomaker.cad.coder import apply_edits, revise
from protomaker.cad.critic import review as look
from protomaker.cad.engine import design
from protomaker.cad.sandbox import CodeError
from protomaker.market import ai, store
from protomaker.plan.planner import plan
from protomaker.spec.parser import parse


@pytest.fixture(scope="module")
def box():
    s = parse("Bel pintu yang bunyi kalau tombol ditekan, dicetak 3D, maksimal 15 cm, dalam ruangan")["spec"]
    return design(s, plan(s))


@pytest.mark.parametrize("provider", ["openai", "anthropic"])
def test_dua_protokol(provider) -> None:
    with stub(lambda s, u, n: "siap", provider) as seen:
        assert llm.test()["answer"] == "siap"
        assert "rahasia" in seen[0]["auth"]
    assert not llm.enabled()


@pytest.mark.parametrize("code,hint", [(401, "kunci API"), (404, "model"), (429, "batas"), (500, "menolak")])
def test_galat_server_dijelaskan(code, hint) -> None:
    with stub(lambda s, u, n: code), pytest.raises(llm.LLMError, match=hint):
        llm.test()


def test_parameter_yang_tidak_didukung_model_baru_dicoba_ulang() -> None:
    """Sebagian model menolak temperature atau max_tokens; permintaan diulang tanpa keduanya."""
    bodies: list = []
    with stub(lambda s, u, n: 400 if "temperature" in bodies[-1]["body"] else "siap") as seen:
        bodies = seen
        assert llm.test()["answer"] == "siap" and len(seen) == 2


def test_server_mati_tidak_menghentikan_parser() -> None:
    config.save_settings({"llm": {"provider": "openai", "base_url": "http://127.0.0.1:9/v1", "model": "x"}})
    try:
        r = parse(LAMA[0][0])
        assert r["engine"] == "rules" and r["spec"].has("airflow")
        assert any("LLM tidak dipakai" in a for a in r["spec"].assumptions)
    finally:
        config.save_settings({"llm": {"provider": "none", "base_url": "", "model": ""}})


def test_llm_menambah_fungsi_tapi_tidak_mengubah_angka_pengguna() -> None:
    answer = {"name": "Kipas Taman Pintar", "summary": "Kipas dengan lampu.", "functions": ["airflow", "light", "roket"], "sources": ["adaptor"], "environment": "outdoor", "pose": "standing", "wifi": True, "unsupported": ["Remote"], "budget": 1, "max_dims": {"w": 1}}
    with stub(lambda s, u, n: f"Tentu!\n```json\n{json.dumps(answer)}\n```"):
        r = parse(LAMA[0][0])
    s = r["spec"]
    assert r["engine"] == "llm" and s.name == "Kipas Taman Pintar"
    assert {f.kind for f in s.functions} == {"airflow", "light"}, "fungsi yang tidak dikenal dibuang"
    assert s.budget == 300000 and s.max_dims.w == 220, "angka yang tertulis di ide tidak boleh diganti"
    assert "solar" in s.sources, "sumber daya yang disebut pengguna didahulukan"


@pytest.mark.parametrize("text", ["maaf saya tidak bisa", "{rusak", "[1,2]", '{"functions": "semua", "name": 5, "sources": 3}'])
def test_jawaban_ngawur_kembali_ke_aturan(text) -> None:
    with stub(lambda s, u, n: text):
        s = parse(LAMA[0][0])["spec"]
    assert s.has("airflow") and s.budget == 300000


# ------------------------------------------------------------------ listing yang meragukan
def test_llm_hanya_menerima_kalau_yakin(clean_market) -> None:
    todo = [r for r in store.candidates("holder-18650-2p") if r["match_status"] == "review"][:3]
    assert len(todo) == 3

    def answer(system, user, n):
        ids = [x["id"] for x in json.loads(user)["judul"]]
        return json.dumps({"items": [{"id": ids[0], "answer": "yes", "confidence": 0.95, "reason": "jelas"}, {"id": ids[1], "answer": "yes", "confidence": 0.6, "reason": "ragu"}, {"id": ids[2], "answer": "no", "confidence": 0.99, "reason": "seri"}, {"id": 999999, "answer": "yes", "confidence": 1}, "aneh"]})
    with stub(answer) as seen:
        got = ai.review("holder-18650-2p")
    assert got["accept"] == 1 and got["reject"] == 1 and got["unsure"] == 1
    asked = json.loads(seen[0]["user"])["judul"]
    now = {r["id"]: r["match_status"] for r in store.candidates("holder-18650-2p")}
    assert now[asked[0]["id"]] == "accept" and now[asked[1]["id"]] == "review" and asked[2]["id"] not in now


# ------------------------------------------------------------------ mengubah kode lewat kalimat
def test_blok_edit() -> None:
    code = "a = 1\nb = 2\n\ndef build(P):\n    return {}\n"
    edit = "<<<<<<< SEARCH\nb = 2\n=======\nb = 3\n>>>>>>> REPLACE"
    assert "b = 3" in apply_edits(code, edit)
    assert "return {'x': 1}" in apply_edits(code, "<<<<<<< SEARCH\nreturn {}\n=======\nreturn {'x': 1}\n>>>>>>> REPLACE")
    with pytest.raises(CodeError, match="tidak ditemukan"):
        apply_edits(code, edit.replace("b = 2", "c = 9"))
    with pytest.raises(CodeError):
        apply_edits(code, "Saya sudah mengubahnya.")


def test_pengubah_kode_belajar_dari_galat(box) -> None:
    """Jawaban pertama ditolak pagar, kedua merusak geometri, ketiga benar. Desain lama tidak tersentuh sampai lolos."""
    head = "def build(P: dict) -> dict[str, Part]:"
    assert box.code.count(head) == 1
    wrap = lambda body: f"<<<<<<< SEARCH\n{head}\n=======\n{body}\n\n\n{head}\n>>>>>>> REPLACE"      # noqa: E731
    turn = {"n": 0}

    def answer(system, user, n):
        turn["n"] += 1
        if turn["n"] == 1:
            return wrap("import os")
        if turn["n"] == 2:
            assert "import “os” tidak diizinkan" in user, "alasan penolakan harus sampai ke model"
            full = user.split("```python\n")[1].split("```")[0]
            return "```python\n" + full.replace(head, "def lama(P: dict) -> dict[str, Part]:") + "\n\ndef build(P):\n    parts = lama(P)\n    parts['cover'] = parts['cover'] + Pos(0, 300, 0) * Box(5, 5, 5)\n    return parts\n```"
        assert "Geometry checks failed" in user
        return "<<<<<<< SEARCH\n    parts['cover'] = parts['cover'] + Pos(0, 300, 0) * Box(5, 5, 5)\n=======\n    parts['body'] = parts['body'] - Pos(0, P['box']['Do'] / 2, 0) * Box(6, 4, 30)\n>>>>>>> REPLACE"

    with stub(answer):
        got, log = revise(box, "beri lubang tirisan di bawah")
    assert [x["ok"] for x in log] == [False, False, True], log
    assert got is not None and got.custom and got.verdict["ok"]
    assert got.parts["body"].volume < box.parts["body"].volume


def test_pengubah_kode_menyerah_tanpa_merusak(box) -> None:
    with stub(lambda s, u, n: "Tidak bisa.") as seen:
        got, log = revise(box, "jadikan bulat")
    assert got is None and len(log) == len(seen) == 4 and not any(x["ok"] for x in log)


# ------------------------------------------------------------------ kritikus visual
def test_kritikus_visual_menerima_enam_gambar(tmp_path, box) -> None:
    from PIL import Image
    (tmp_path / "gambar").mkdir()
    for v in ("iso", "front", "right", "back", "top", "section"):
        Image.new("RGB", (40, 30), "#fff").save(tmp_path / "gambar" / f"{v}.png")
    bad = {"verdict": "fail", "summary": "Saklar terbalik.", "issues": [{"view": "front", "problem": "Saklar terbalik", "severity": "major", "fix": "rotate"}, "aneh"]}
    with stub(lambda s, u, n: json.dumps(bad), vision=True) as seen:
        r = look(box.spec, tmp_path, box.verdict["checks"])
        assert seen[0]["images"] == 6 and r["verdict"] == "fail" and len(r["issues"]) == 1
    soft = {"verdict": "fail", "summary": "Kecil saja.", "issues": [{"view": "front", "problem": "x", "severity": "minor"}]}
    with stub(lambda s, u, n: json.dumps(soft), vision=True):
        assert look(box.spec, tmp_path, [])["verdict"] == "pass", "keluhan kecil tidak boleh menggagalkan desain"
