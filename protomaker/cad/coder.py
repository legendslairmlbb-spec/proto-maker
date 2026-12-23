"""LLM sebagai pengubah kode topologi, selalu lewat sandbox dan verifikator.

Kode lama tidak pernah ditimpa sebelum hasil barunya lulus semua pemeriksaan
wajib. Kesalahan (traceback atau pemeriksaan yang gagal) dikirim balik ke model
sampai batas percobaan habis.
"""

from __future__ import annotations

import json
import re
from dataclasses import replace
from typing import Any, Callable

from .. import llm
from . import sandbox
from .assembly import place
from .engine import Design, topology
from .verify import verify

MAX_TRIES = 4
SYSTEM = """You edit parametric CAD code written in Python with build123d. You receive the current file, the JSON parameters P, and a change request.

Hard rules:
- Keep the function build(P) -> dict[str, Part] and keep the same part names.
- Import only build123d and math. No file, network, or system access.
- Never hard-code component sizes. Every component position and size comes from P. You may add small design constants.
- Axes in mm: X right (seen from the front), Y front to back (front outer face at Y=0), Z up (bottom at Z=0). Faces front/cover use (X,Z), right/left use (Y,Z), top/bottom use (X,Y).
- Keep every cutout, bracket, screw post and hole that the code already makes. Each part must stay one closed solid and must not touch any component.
- 3D print rules: walls at least 1.2 mm, no overhang wider than 14 mm in print orientation (the body prints front-face down).

Answer with one or more edit blocks and nothing else:
<<<<<<< SEARCH
exact lines from the current file
=======
replacement lines
>>>>>>> REPLACE
Each SEARCH text must appear exactly once in the file. If the change is large you may instead answer with the whole new file in one ```python block."""

BLOCK = re.compile(r"<{5,}\s*SEARCH\s*\n(.*?)\n?={5,}\s*\n(.*?)\n?>{5,}\s*REPLACE", re.S)


def apply_edits(code: str, reply: str) -> str:
    """Terapkan blok SEARCH/REPLACE, atau ambil berkas penuh bila model menulis ulang semuanya."""
    blocks = BLOCK.findall(reply)
    if not blocks:
        full = llm.extract_code(reply)
        if "def build(" in full:
            return full
        raise sandbox.CodeError("Jawaban tidak berisi blok SEARCH/REPLACE maupun berkas penuh dengan build(P)")
    out = code
    for old, new in blocks:
        if out.count(old) == 1:
            out = out.replace(old, new)
            continue
        # Toleransi beda spasi di ujung baris atau indentasi keseluruhan.
        want = [ln.strip() for ln in old.strip("\n").split("\n")]
        have = out.split("\n")
        spots = [i for i in range(len(have) - len(want) + 1) if [ln.strip() for ln in have[i:i + len(want)]] == want]
        if len(spots) != 1:
            raise sandbox.CodeError(f"Potongan SEARCH {'tidak ditemukan' if not spots else 'muncul lebih dari sekali'}: {old.strip()[:120]}")
        i = spots[0]
        shift = len(have[i]) - len(have[i].lstrip()) - (len(old.split("\n")[0]) - len(old.split("\n")[0].lstrip()))
        lines = [(" " * shift + ln if shift > 0 else ln[-shift:] if shift < 0 and ln[:-shift].strip() == "" else ln) if ln.strip() else ln for ln in new.split("\n")]
        have[i:i + len(want)] = lines
        out = "\n".join(have)
    return out


def _brief(P: dict[str, Any]) -> str:
    return json.dumps({k: v for k, v in P.items() if v not in (None, [], {})}, ensure_ascii=False, separators=(",", ":"))[:7000]


def revise(d: Design, request: str, say: Callable[[str], None] = lambda _t: None, tries: int = MAX_TRIES) -> tuple[Design | None, list[dict[str, Any]]]:
    """Minta perubahan bentuk. Hasil: (desain baru atau None, catatan tiap percobaan)."""
    log: list[dict[str, Any]] = []
    trouble, code = "", d.code
    for n in range(1, tries + 1):
        say(f"LLM menulis perubahan, percobaan {n}")
        user = f"Change request: {request}\n\nParameters P (JSON):\n{_brief(d.P)}\n\nCurrent file:\n```python\n{code}\n```"
        if trouble:
            user += f"\n\nYour previous answer was rejected:\n{trouble}\nFix it and answer again against the current file above."
        entry: dict[str, Any] = {"round": n, "changes": [request[:200]], "ok": False, "failed": [], "by": "llm"}
        log.append(entry)
        try:
            new_code = apply_edits(code, llm.ask(SYSTEM, user, max_tokens=9000, timeout=240))
            if new_code.strip() == d.code.strip():
                raise sandbox.CodeError("Kode tidak berubah sama sekali")
            say(f"Membangun ulang model, percobaan {n}")
            parts = sandbox.run(new_code, d.P)
            missing = set(d.parts) - set(parts)
            if missing:
                raise sandbox.CodeError(f"Bagian hilang dari hasil build(P): {', '.join(sorted(missing))}")
        except (sandbox.CodeError, llm.LLMError) as e:
            entry["failed"] = [{"title": "Kode ditolak", "detail": str(e)[:300]}]
            trouble = str(e)[:900]
            if isinstance(e, llm.LLMError):
                break
            continue
        placed = place(d.P, d.circuit, d.layout)
        say(f"Memeriksa hasil, percobaan {n}")
        v = verify(d.spec, d.P, parts, placed, d.rules, topology(d.rules["method"]).PRINT_ROTATION)
        failed = [c for c in v["checks"] if c["status"] == "fail"]
        entry.update(ok=v["ok"], size=v["facts"]["size"], failed=[{"title": c["title"], "detail": c["detail"]} for c in failed])
        if v["ok"]:
            return replace(d, parts=parts, placed=placed, verdict=v, code=new_code, custom=True), log
        code = new_code
        trouble = "Geometry checks failed:\n" + "\n".join(f"- {c['title']}: {c['detail']}" for c in failed)
    return None, log
