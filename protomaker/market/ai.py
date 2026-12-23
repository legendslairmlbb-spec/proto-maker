"""LLM untuk listing yang tidak bisa diputuskan oleh aturan: varian membingungkan, istilah lokal, judul campur."""

from __future__ import annotations

import json
from typing import Any

from .. import db, llm
from ..registry import registry
from . import store

SYSTEM = """Anda mencocokkan judul produk marketplace Indonesia dengan satu komponen kanonik.
Untuk tiap judul, tentukan apakah barang yang dijual benar-benar komponen itu, termasuk tegangan, ukuran, jumlah slot, dan jenis portnya.
Kalau informasi pentingnya tidak disebut di judul, jawab "unsure". Jangan menebak.
Balas HANYA JSON: {"items":[{"id":1,"answer":"yes"|"no"|"unsure","confidence":0.0,"reason":"alasan singkat"}]}"""


def review(component_id: str, limit: int = 20) -> dict[str, int]:
    comp = registry.get(component_id)
    todo = [r for r in store.candidates(component_id) if r["match_status"] == "review" and r["method"] != "user"][:limit]
    count = {"accept": 0, "reject": 0, "unsure": 0}
    if not todo:
        return count
    ask = {"komponen": comp["name"], "syarat": {k: v.get("v") for k, v in comp["match"].get("attrs", {}).items()}, "judul": [{"id": r["id"], "judul": r["title"], "varian": [v["name"] for v in r["variants"]][:8], "harga": r["price"]} for r in todo]}
    out = llm.ask_json(SYSTEM, json.dumps(ask, ensure_ascii=False), max_tokens=2500)
    known = {r["id"]: r for r in todo}
    with db.write() as c:
        for x in out.get("items") or []:
            r = known.get(x.get("id")) if isinstance(x, dict) else None
            if r is None:
                continue
            try:
                conf = min(1.0, max(0.0, float(x.get("confidence", 0))))
            except (TypeError, ValueError):
                conf = 0.0
            answer = x.get("answer")
            status = "accept" if answer == "yes" and conf >= 0.85 else "reject" if answer == "no" and conf >= 0.85 else "review"
            count[{"accept": "accept", "reject": "reject"}.get(status, "unsure")] += 1
            d = json.loads(db.row("SELECT detail FROM matches WHERE listing_id=? AND component_id=?", (r["id"], component_id))["detail"])
            d["reasons"] = [*d.get("reasons", []), f"LLM: {str(x.get('reason', ''))[:160]}"]
            if status == "accept":
                d["needs_variant"] = False
            c.execute("UPDATE matches SET status=?, method=?, detail=?, updated=? WHERE listing_id=? AND component_id=?", (status, "llm" if status != "review" else "rule", json.dumps(d, ensure_ascii=False), db.now(), r["id"], component_id))
    return count
