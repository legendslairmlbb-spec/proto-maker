"""Kritikus visual: model bahasa-gambar menilai render dari enam arah.

Dipanggil hanya setelah pemeriksaan geometri lulus. Tugasnya menangkap hal yang
sulit dirumuskan sebagai angka, misalnya tombol yang terbalik atau proporsi yang
janggal. Keputusan lulus tetap di tangan verifikator deterministik.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from .. import llm
from ..spec.schema import Spec

VIEWS = ("iso", "front", "right", "back", "top", "section")
SYSTEM = """You are a strict industrial-design reviewer. You see renders of one product in this order: isometric, front, right side, back, top, and a cut section (cut faces are orange).
Judge only what is visible. Look for: parts that float or intersect, openings that are blocked or missing, controls or screens that are upside down or unreachable, fan openings covered by other parts, uneven or odd proportions, and anything that would stop a person from assembling or using it.
Do not comment on render quality, colour, lighting, missing cables, missing logos, or missing rubber feet.
Answer with ONE JSON object only:
{"verdict":"pass"|"fail","summary":"one sentence in Indonesian","issues":[{"view":"front","problem":"in Indonesian","severity":"minor"|"major","fix":"short instruction in English for the CAD coder"}]}
Use "fail" only if at least one issue is major."""


def review(spec: Spec, folder: Path, checks: list[dict[str, Any]]) -> dict[str, Any]:
    images = [(folder / "gambar" / f"{v}.png").read_bytes() for v in VIEWS]
    facts = "; ".join(f"{c['title']}: {c['status']}" for c in checks)
    out = llm.ask_json(SYSTEM, f"Product: {spec.name}. {spec.summary}\nDeterministic checks already passed: {facts}", images, max_tokens=1500, timeout=180)
    issues = []
    for i in out.get("issues") or []:
        if isinstance(i, dict) and i.get("problem"):
            issues.append({"view": str(i.get("view", ""))[:20], "problem": str(i["problem"])[:240], "severity": "major" if i.get("severity") == "major" else "minor", "fix": str(i.get("fix", ""))[:300]})
    major = [i for i in issues if i["severity"] == "major"]
    return {"verdict": "fail" if out.get("verdict") == "fail" and major else "pass", "summary": str(out.get("summary", ""))[:300], "issues": issues[:8]}
