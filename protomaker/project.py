"""Proyek: tahapan kerja, dua titik persetujuan, versi, dan pekerjaan CAD di latar belakang.

Tahapan: spec -> components -> (setuju) design -> drawings -> (setuju) shopping -> assembly.
Data proyek disimpan sebagai JSON di SQLite; berkas hasil tiap versi disimpan di
folder `proyek/<nama>/v<nomor>` supaya bisa dibuka langsung dari File Explorer.
"""

from __future__ import annotations

import json
import os
import re
import secrets
import shutil
import subprocess
import sys
import threading
import time
import unicodedata
from pathlib import Path
from typing import Any

from . import config, db, llm
from .market import fit, store
from .market.picker import choose
from .output import bom as bom_mod
from .plan.planner import PlanError, options_for, plan as make_plan
from .plan.savings import suggest
from .registry import registry, size_text, sizes_of
from .spec.parser import apply_answers, parse, questions
from .spec.schema import Spec

STAGES = ("spec", "components", "design", "drawings", "shopping", "assembly")
JOB_TIMEOUT = 900
_locks: dict[str, threading.RLock] = {}
_guard = threading.Lock()
_running: dict[str, subprocess.Popen] = {}


class ProjectError(ValueError):
    """Permintaan tidak bisa dilakukan sekarang; pesannya ditampilkan apa adanya."""


def _lock(pid: str) -> threading.RLock:
    with _guard:
        return _locks.setdefault(pid, threading.RLock())


# ------------------------------------------------------------------ simpan dan baca
def load(pid: str) -> dict[str, Any]:
    r = db.row("SELECT * FROM projects WHERE id=?", (pid,))
    if r is None:
        raise KeyError("Proyek tidak ditemukan")
    data = json.loads(r["data"])
    data.update(id=r["id"], name=r["name"], idea=r["idea"], stage=r["stage"], created=r["created"], updated=r["updated"])
    return data


def _save(p: dict[str, Any], touch: bool = True) -> dict[str, Any]:
    now = db.now() if touch else p["updated"]
    p["updated"] = now
    data = {k: v for k, v in p.items() if k not in ("id", "name", "idea", "stage", "created", "updated")}
    with db.write() as c:
        c.execute("INSERT INTO projects(id,name,idea,stage,created,updated,data) VALUES(?,?,?,?,?,?,?) ON CONFLICT(id) DO UPDATE SET name=excluded.name, idea=excluded.idea, stage=excluded.stage, updated=excluded.updated, data=excluded.data",
                  (p["id"], p["name"], p["idea"], p["stage"], p["created"], now, json.dumps(data, ensure_ascii=False)))
    return p


def slug(name: str) -> str:
    s = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", "-", s).strip("-")[:40] or "proyek"


def folder(p: dict[str, Any], version: int | None = None) -> Path:
    base = config.DATA_DIR / p["folder"]
    return base / f"v{version}" if version else base


def listing() -> list[dict[str, Any]]:
    out = []
    for r in db.rows("SELECT id, name, idea, stage, created, updated, data FROM projects ORDER BY updated DESC"):
        d = json.loads(r.pop("data"))
        v = d["versions"][-1] if d["versions"] else None
        out.append({**r, "version": d["version"], "cover": f"/files/{r['id']}/v{v['n']}/gambar/cover.png" if v else None, "total": (d.get("bom") or {}).get("total"), "size": v["size"] if v else None,
                    "ok": v["ok"] if v else None, "running": d["job"]["state"] == "running", "fabrication": d["spec"]["fabrication"]})
    return out


def using(component_id: str) -> list[str]:
    """Nama proyek yang memakai komponen ini, termasuk di versi lamanya."""
    return [r["name"] for r in db.rows("SELECT name, data FROM projects ORDER BY updated DESC") if json.dumps(component_id) in r["data"]]


# ------------------------------------------------------------------ membuat dan mengubah spesifikasi
def create(idea: str) -> dict[str, Any]:
    r = parse(idea)
    pid = secrets.token_hex(4)
    spec: Spec = r["spec"]
    p = {
        "id": pid, "name": spec.name, "idea": idea.strip(), "stage": "spec", "created": db.now(), "updated": db.now(), "folder": f"{slug(spec.name)}-{pid}",
        "spec": spec.model_dump(), "given": r["given"], "questions": r["questions"], "engine": r["engine"], "plan": None, "fixed": {}, "avoid": [], "cells": None,
        "approved": {"components": None, "drawings": None}, "version": 0, "versions": [], "design": None, "bom": None, "locked": {}, "owned": [], "substitutions": [],
        "job": {"state": "idle"}, "code": None,
    }
    if not spec.functions:
        p["questions"] = []
    return _save(p)


def update_spec(pid: str, change: dict[str, Any], answers: dict[str, str] | None = None) -> dict[str, Any]:
    """Ubah spesifikasi. Hasil yang bergantung padanya dihitung ulang; versi desain lama tetap tersimpan."""
    with _lock(pid):
        p = load(pid)
        _idle(p)
        spec = Spec(**p["spec"])
        if answers is not None:
            spec = apply_answers(spec, answers, p["questions"])
            p["questions"] = []
        if change:
            allowed = {k: v for k, v in change.items() if k in Spec.model_fields and k not in ("unsupported",)}
            data = {**spec.model_dump(), **allowed}
            if "functions" in allowed:
                old = {f["kind"]: f for f in spec.model_dump()["functions"]}
                data["functions"] = [{**old.get(f["kind"], {}), **f, "params": {**(old.get(f["kind"], {}).get("params") or ({"size_mm": 120} if f["kind"] == "airflow" else {})), **(f.get("params") or {})}} for f in allowed["functions"]]
            spec = Spec(**data)
        p["spec"], p["name"] = spec.model_dump(), spec.name
        if any(k in change for k in ("functions", "sources", "wifi")):
            p["fixed"], p["cells"], p["avoid"] = {}, None, []
        p["approved"] = {"components": None, "drawings": None}
        p["code"] = p["code"] if p["code"] and set(change) <= {"name", "budget", "body_color", "accent_color"} else None
        if spec.functions and not p["questions"]:
            _replan(p)
            p["stage"] = "components"
        else:
            p["stage"] = "spec"
        return _save(p)


def _replan(p: dict[str, Any]) -> None:
    p["plan"] = make_plan(Spec(**p["spec"]), fixed=p["fixed"], avoid=set(p["avoid"]), cells=p["cells"])


def _idle(p: dict[str, Any]) -> None:
    if p["job"]["state"] == "running":
        raise ProjectError("Desain sedang dibuat. Tunggu selesai atau batalkan dulu.")


def choose_component(pid: str, slot: str | None, component_id: str | None, cells: int | None = None) -> dict[str, Any]:
    """Pilihan pengguna untuk satu fungsi. `component_id=None` mengembalikan ke pilihan otomatis."""
    with _lock(pid):
        p = load(pid)
        _idle(p)
        if not p["plan"]:
            raise ProjectError("Lengkapi spesifikasi dulu")
        before = {s["slot"]: s["component_id"] for s in p["plan"]["slots"]}
        fixed = dict(p["fixed"])
        if slot:
            if component_id:
                now = next((s for s in p["plan"]["slots"] if s["slot"] == slot), None)
                if now is None or component_id not in now["options"] + [now["component_id"]]:
                    raise ProjectError("Komponen itu tidak bisa mengisi fungsi ini")
                fixed[slot] = component_id
            else:
                fixed.pop(slot, None)
        new = make_plan(Spec(**p["spec"]), fixed=fixed, avoid=set(p["avoid"]) - set(fixed.values()), cells=cells or p["cells"])
        p["fixed"], p["plan"] = fixed, new
        if cells:
            p["cells"] = cells
        _log_swaps(p, before, "Dipilih pengguna", "user")
        _reopen(p)
        return _save(p)


def _log_swaps(p: dict[str, Any], before: dict[str, str], reason: str, source: str) -> None:
    for s in p["plan"]["slots"]:
        old = before.get(s["slot"])
        if old and old != s["component_id"]:
            p["substitutions"].append({"at": db.now(), "slot": s["slot"], "label": s["label"], "from": old, "to": s["component_id"], "reason": reason, "source": source})


def _reopen(p: dict[str, Any]) -> None:
    p["approved"] = {"components": None, "drawings": None}
    p["stage"] = "components"


def substitute(pid: str, component_id: str, reason: str) -> dict[str, Any]:
    """Komponen habis atau terlalu mahal: hindari, rencanakan ulang dengan kode desain yang sama."""
    with _lock(pid):
        p = load(pid)
        _idle(p)
        before = {s["slot"]: s["component_id"] for s in p["plan"]["slots"]}
        avoid = sorted(set(p["avoid"]) | {component_id})
        fixed = {k: v for k, v in p["fixed"].items() if v != component_id}
        new = make_plan(Spec(**p["spec"]), fixed=fixed, avoid=set(avoid), cells=p["cells"])
        short = registry.get(component_id)["short"]
        if any(s["component_id"] == component_id for s in new["slots"]):
            raise ProjectError(f"Belum ada pengganti untuk {short} di registry. Coba cek toko lain, atau tambahkan komponen serupa di halaman Komponen.")
        if p["plan"]["validation"]["ok"] and not new["validation"]["ok"]:
            why = next(c for c in new["validation"]["checks"] if c["status"] == "fail")
            other = ", ".join(sorted({registry.get(s["component_id"])["short"] for s in new["slots"] if s["component_id"] not in before.values()}))
            raise ProjectError(f"Pengganti {short} yang ada ({other or 'tidak ada'}) tidak lolos pemeriksaan. {why['title']}: {why['detail']} Coba cek toko lain.")
        p["avoid"], p["fixed"], p["plan"] = avoid, fixed, new
        _log_swaps(p, before, reason, "stock" if "habis" in reason.lower() else "budget")
        _reopen(p)
        return _save(p)


# ------------------------------------------------------------------ belanja
def refresh_bom(p: dict[str, Any]) -> dict[str, Any] | None:
    d = p.get("design")
    if not d:
        return None
    p["bom"] = bom_mod.build(d["lines"], Spec(**p["spec"]), d["slot_of"], {k: int(v) for k, v in p["locked"].items()}, set(p["owned"]))
    return p["bom"]


def shopping(pid: str, *, lock: tuple[str, int | None] | None = None, own: tuple[str, bool] | None = None) -> dict[str, Any]:
    """Kunci pilihan barang, atau tandai barang yang sudah dimiliki. Sebelum desain dibuat, pilihannya disimpan dulu."""
    with _lock(pid):
        p = load(pid)
        if lock:
            cid, lid = lock
            if lid is None:
                p["locked"].pop(cid, None)
            else:
                if not any(r["id"] == lid for r in store.candidates(cid)):
                    raise ProjectError("Listing itu bukan untuk komponen ini")
                p["locked"][cid] = lid
        if own:
            p["owned"] = sorted((set(p["owned"]) | {own[0]}) if own[1] else (set(p["owned"]) - {own[0]}))
        refresh_bom(p)
        _write_shopping(p)
        return _save(p)


def lines(p: dict[str, Any]) -> list[dict[str, Any]]:
    """Semua barang yang dibutuhkan: dari desain kalau sudah ada, selain itu dari rangkaian."""
    return (p.get("design") or {}).get("lines") or (p.get("plan") or {}).get("lines") or []


def picks(p: dict[str, Any]) -> dict[str, dict[str, Any]]:
    """Barang yang akan dibeli dan kecocokannya dengan gambar. Yang belum ada di daftar belanja dipilih dari rangkaian."""
    rows = (p["bom"] or {}).get("rows", []) if p.get("design") else []
    rest = [ln for ln in (p.get("plan") or {}).get("lines", []) if ln["component_id"] not in {*p["owned"], *(r["component_id"] for r in rows)}]
    chosen = choose(rest, locked={k: int(v) for k, v in p["locked"].items()}) if rest else {"lines": []}
    return {r["component_id"]: {"listing": r["listing"], "fit": r.get("fit")} for r in rows if r["listing"]} | {
        ln["component_id"]: {"listing": bom_mod.slim(ln["listing"]), "fit": fit.of(registry.get(ln["component_id"]), ln["listing"])} for ln in chosen["lines"] if ln["listing"]}


def refresh_shopping(pid: str) -> None:
    """Hitung ulang daftar belanja setelah data toko berubah."""
    with _lock(pid):
        p = load(pid)
        if p["design"]:
            refresh_bom(p)
            _write_shopping(p)
            _save(p, touch=False)


def _write_shopping(p: dict[str, Any]) -> None:
    f = folder(p, p["version"])
    if f.exists() and p["bom"]:
        (f / "belanja.json").write_text(json.dumps(p["bom"], ensure_ascii=False, indent=2), encoding="utf-8")
        (f / "belanja.csv").write_text(bom_mod.to_csv(p["bom"]), encoding="utf-8")


def attention(p: dict[str, Any]) -> list[dict[str, Any]]:
    """Hal yang perlu keputusan pengguna. Penggantian komponen didahulukan, supaya desainnya cukup dibuat ulang sekali."""
    out: list[dict[str, Any]] = []
    seen = lambda f: ((f or {}).get("shape") or {}).get("state") == "same"      # noqa: E731  bentuknya sudah dipastikan dari foto atau oleh pengguna
    for s in (p.get("plan") or {}).get("slots", []):
        cid = s["component_id"]
        a = store.availability(cid, s["qty"])
        if a["state"] == "out":
            out.append({"kind": "out", "component_id": cid, "text": f"{registry.get(cid)['name']} habis di semua toko yang tercatat.", "can_swap": bool(s["options"])})
        elif a["state"] == "review" and cid not in p["owned"]:
            sure = [r for r in store.candidates(cid) if r["match_status"] == "accept"]
            if sure and all(any(f["kind"] in ("size", "shape") for f in r["flags"]) for r in sure):
                out.append({"kind": "fit", "component_id": cid, "text": f"Semua {registry.get(cid)['short']} yang tercatat beda dari gambar. Cari lagi, atau pilih satu lalu samakan gambarnya.", "can_swap": bool(s["options"])})
        other = registry.get(cid).get("twin")
        if other in s["options"] and cid not in p["owned"] and not seen((picks(p).get(cid) or {}).get("fit")) and any(store.usable(r, s["qty"]) and seen(fit.of(registry.get(other), r)) for r in store.candidates(other)):
            out.append({"kind": "twin", "component_id": cid, "slot": s["slot"], "to": other, "can_swap": False,
                        "text": f"Belum ada barang yang sudah dipastikan sama dengan {registry.get(cid)['name']}. Untuk {registry.get(other)['name']} sudah ada, dan fungsinya sama."})
    return out + _stale(p)


def _as_drawn(cid: str, old: dict[str, Any]) -> dict[str, float]:
    """Ukuran penting komponen saat versi lama digambar. Versi pertama aplikasi menyimpan diameter lubangnya saja, bukan ulirnya."""
    m = old["mount"]
    if m["type"] == "nut" and "thread" not in m:
        now = registry.get(cid)["mount"]
        return {"hole": round(m["hole"] - now["hole"] + now["thread"], 2)}
    return sizes_of(old)


def _stale(p: dict[str, Any]) -> list[dict[str, Any]]:
    """Komponen yang ukurannya berubah setelah gambar versi ini dibuat."""
    d = p.get("design")
    if not d:
        return []
    old = {k: v for k, v in config.read_json(folder(p, p["version"]) / "komponen.json", {}).get("registry", {}).items() if registry.has(k)}
    used = d.get("dims") or {k: _as_drawn(k, v) for k, v in old.items()}      # versi lama tidak mencatatnya: baca dari berkas yang disimpan bersama gambarnya
    changed = {cid: (was, sizes_of(registry.get(cid))) for cid, was in used.items() if registry.has(cid) and was != sizes_of(registry.get(cid))}
    raised = [cid for cid, was in old.items() if was["mount"].get("lift", 0) != registry.get(cid)["mount"].get("lift", 0)]
    if not changed and not raised:
        return []
    short = lambda cid: registry.get(cid)["short"]            # noqa: E731
    say = []
    if changed:
        parts = [f"{short(cid)} dari {size_text(registry.get(cid), a)} mm menjadi {size_text(registry.get(cid), b)} mm" for cid, (a, b) in changed.items()]
        say.append(f"Ukuran berubah setelah gambar v{p['version']} dibuat: {'; '.join(parts)}.")
    else:
        say.append(f"Cara memasang berubah setelah gambar v{p['version']} dibuat.")
    for cid in raised:
        say.append(f"{short(cid)} sekarang diberi ruang {registry.get(cid)['mount'].get('lift', 0):g} mm di bawahnya supaya yang berkaki solder juga muat.")
    return [{"kind": "stale", "component_id": next(iter([*changed, *raised])), "text": f"{' '.join(say)} Buat ulang desain supaya casingnya pas.", "can_swap": False}]


# ------------------------------------------------------------------ persetujuan
def approve(pid: str, gate: str, note: str = "") -> dict[str, Any]:
    with _lock(pid):
        p = load(pid)
        _idle(p)
        if gate == "components":
            if not p["plan"]:
                raise ProjectError("Belum ada komponen yang bisa disetujui")
            if not p["plan"]["validation"]["ok"]:
                raise ProjectError("Masih ada pemeriksaan kelistrikan yang gagal")
            p["approved"]["components"] = db.now()
            _save(p)
            return start_design(pid, note=note or "Komponen disetujui")
        if gate == "drawings":
            if not p["design"]:
                raise ProjectError("Belum ada desain yang bisa disetujui")
            if not p["design"]["ok"]:
                raise ProjectError("Desain ini belum lolos pemeriksaan geometri")
            p["approved"]["drawings"] = db.now()
            p["stage"] = "shopping"
            refresh_bom(p)
            _write_shopping(p)
            return _save(p)
        raise ProjectError("Titik persetujuan tidak dikenal")


# ------------------------------------------------------------------ pekerjaan CAD
def start_design(pid: str, *, request: str = "", code: str | None = None, reset_code: bool = False, note: str = "") -> dict[str, Any]:
    with _lock(pid):
        p = load(pid)
        _idle(p)
        if not p["approved"]["components"]:
            raise ProjectError("Setujui komponen dulu sebelum membuat desain")
        if request and not llm.enabled():
            raise ProjectError("Perubahan bentuk lewat perintah butuh LLM. Atur dulu di halaman Pengaturan.")
        if code is not None:
            from .cad.sandbox import CodeError, check
            try:
                check(code)
            except CodeError as e:
                raise ProjectError(str(e)) from None
        version = max([v["n"] for v in p["versions"]], default=0) + 1
        use = None if reset_code else code if code is not None else p["code"]
        job = {"spec": p["spec"], "plan": p["plan"], "fixed": p["fixed"], "avoid": p["avoid"], "cells": p["cells"], "code": use, "request": request, "version": version, "folder": str(folder(p, version)), "locked": p["locked"], "owned": p["owned"]}
        work = config.DATA_DIR / ".kerja"
        work.mkdir(parents=True, exist_ok=True)
        jid = f"{pid}-{version}-{secrets.token_hex(3)}"
        src, dst = work / f"{jid}.json", work / f"{jid}.hasil.json"
        src.write_text(json.dumps(job, ensure_ascii=False), encoding="utf-8")
        env = {**os.environ, "PROTOMAKER_DATA": str(config.DATA_DIR), "PYTHONIOENCODING": "utf-8", "PYTHONUTF8": "1"}
        flags = {"creationflags": 0x08000000} if os.name == "nt" else {}
        proc = subprocess.Popen([sys.executable, "-m", "protomaker.worker", str(src), str(dst)], cwd=str(config.ROOT), env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, encoding="utf-8", errors="replace", **flags)
        _running[pid] = proc
        p["stage"] = "design"
        p["job"] = {"state": "running", "id": jid, "started": db.now(), "step": "Menyiapkan mesin CAD", "steps": [], "note": request or note, "pid": proc.pid}
        _save(p)
        threading.Thread(target=_watch, args=(pid, jid, proc, src, dst, version, request or note), daemon=True).start()
        return p


def _watch(pid: str, jid: str, proc: subprocess.Popen, src: Path, dst: Path, version: int, note: str) -> None:
    tail: list[str] = []
    drain = threading.Thread(target=lambda: tail.extend(proc.stderr.read().splitlines()[-12:]), daemon=True)      # type: ignore[union-attr]
    drain.start()
    timer = threading.Timer(JOB_TIMEOUT, proc.kill)
    timer.start()
    try:
        for line in proc.stdout:                                  # type: ignore[union-attr]
            try:
                step = json.loads(line)["step"]
            except (ValueError, KeyError, TypeError):
                continue
            with _lock(pid):
                p = load(pid)
                if p["job"].get("id") != jid:
                    return
                p["job"]["step"] = step
                p["job"]["steps"] = [*p["job"]["steps"], {"at": db.now(), "text": step}][-60:]
                _save(p, touch=False)
        proc.wait(timeout=30)
        drain.join(timeout=5)
    except (KeyError, subprocess.TimeoutExpired):
        proc.kill()
    finally:
        timer.cancel()
        _running.pop(pid, None)
    try:
        result = json.loads(dst.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        result = {"error": "Proses CAD berhenti sebelum selesai. " + (" ".join(tail[-2:]) if tail else ""), "rounds": [], "internal": True}
    for f in (src, dst):
        f.unlink(missing_ok=True)
    with _lock(pid):
        try:
            p = load(pid)
        except KeyError:
            return
        if p["job"].get("id") != jid:
            return
        took = round(db.now() - p["job"]["started"], 1)
        if "error" in result:
            p["job"] = {"state": "failed", "error": result["error"], "rounds": result.get("rounds", []), "steps": p["job"]["steps"], "seconds": took, "note": note}
            p["stage"] = "design" if p["design"] is None else p["stage"]
            _save(p)
            return
        r = result["result"]
        p["version"] = version
        p["plan"] = r.pop("plan")
        for s in r["swaps"]:
            p["substitutions"].append({"at": db.now(), **s, "source": "size"})
        if r["custom_code"]:
            p["code"] = (folder(p, version) / "desain.py").read_text(encoding="utf-8")
        else:
            p["code"] = None
        p["bom"] = r.pop("bom")
        p["design"] = r
        p["versions"].append({"n": version, "at": db.now(), "note": note, "ok": r["ok"], "size": r["facts"]["size"], "total": p["bom"]["total"], "custom_code": r["custom_code"], "components": sorted({s["component_id"] for s in p["plan"]["slots"]})})
        p["job"] = {"state": "done", "steps": p["job"]["steps"], "seconds": took, "note": note}
        p["approved"]["drawings"] = None
        p["stage"] = "drawings"
        _save(p)
        (folder(p, version) / "proyek.json").write_text(json.dumps({"spec": p["spec"], "plan": p["plan"], "design": p["design"], "bom": p["bom"], "code": p["code"], "fixed": p["fixed"], "avoid": p["avoid"], "cells": p["cells"], "substitutions": p["substitutions"]}, ensure_ascii=False), encoding="utf-8")


def cancel(pid: str) -> dict[str, Any]:
    with _lock(pid):
        p = load(pid)
        proc = _running.pop(pid, None)
        if proc:
            proc.kill()
        if p["job"]["state"] == "running":
            p["job"] = {"state": "idle", "steps": p["job"].get("steps", [])}
            p["stage"] = "drawings" if p["design"] else "components"
            p["approved"]["components"] = p["approved"]["components"] if p["design"] else None
            _save(p)
        return p


def _fresh_options(p: dict[str, Any]) -> bool:
    """Pilihan pengganti dihitung ulang dengan registry yang sekarang, supaya proyek lama mengenal komponen baru."""
    changed = False
    for s in (p.get("plan") or {}).get("slots", []):
        if registry.has(s["component_id"]):
            now = [c["id"] for c in options_for(s["slot"], registry.get(s["component_id"]), Spec(**p["spec"]))]
            changed, s["options"] = changed or now != s["options"], now
    return changed


def recover() -> None:
    """Saat server dinyalakan: pekerjaan yang terputus ditandai supaya bisa diulang, dan proyek lama disesuaikan dengan registry baru."""
    for r in db.rows("SELECT id FROM projects"):
        p = load(r["id"])
        changed = _fresh_options(p)
        if p["job"]["state"] == "running":
            p["job"] = {"state": "failed", "error": "Server dimatikan saat desain sedang dibuat. Jalankan ulang desainnya.", "rounds": [], "steps": p["job"].get("steps", [])}
            changed = True
        if changed:
            _save(p, touch=False)
    work = config.DATA_DIR / ".kerja"
    if work.exists():
        for f in work.iterdir():
            f.unlink(missing_ok=True)


def restore(pid: str, version: int) -> dict[str, Any]:
    """Jadikan versi lama sebagai versi aktif. Versi yang lebih baru tidak dihapus."""
    with _lock(pid):
        p = load(pid)
        _idle(p)
        path = folder(p, version) / "proyek.json"
        if not any(v["n"] == version for v in p["versions"]) or not path.exists():
            raise ProjectError("Versi itu tidak ditemukan")
        old = json.loads(path.read_text(encoding="utf-8"))
        p.update({k: old[k] for k in ("spec", "plan", "design", "bom", "code", "fixed", "avoid", "cells")})
        p["name"], p["version"], p["stage"] = old["spec"]["name"], version, "drawings"
        p["approved"] = {"components": db.now(), "drawings": None}
        refresh_bom(p)
        return _save(p)


def delete(pid: str) -> None:
    with _lock(pid):
        p = load(pid)
        cancel(pid)
        base = folder(p).resolve()
        if base.parent == config.DATA_DIR.resolve() and base.exists():
            shutil.rmtree(base, ignore_errors=True)
        with db.write() as c:
            c.execute("DELETE FROM projects WHERE id=?", (pid,))


def savings(pid: str) -> list[dict[str, Any]]:
    p = load(pid)
    if not p["plan"]:
        return []
    try:
        return suggest(Spec(**p["spec"]), p["plan"], p["fixed"], set(p["avoid"]), p["cells"])
    except PlanError:
        return []


def apply_saving(pid: str, fixed: dict[str, str], cells: int | None) -> dict[str, Any]:
    with _lock(pid):
        p = load(pid)
        _idle(p)
        before = {s["slot"]: s["component_id"] for s in p["plan"]["slots"]}
        clean = {k: v for k, v in fixed.items() if registry.has(v)}
        p["plan"] = make_plan(Spec(**p["spec"]), fixed=clean, avoid=set(p["avoid"]), cells=cells)
        p["fixed"], p["cells"] = clean, cells
        _log_swaps(p, before, "Memilih usulan hemat", "budget")
        _reopen(p)
        return _save(p)


def wait(pid: str, timeout: float = 600) -> dict[str, Any]:
    """Untuk pengujian: tunggu pekerjaan selesai."""
    end = time.time() + timeout
    while time.time() < end:
        p = load(pid)
        if p["job"]["state"] != "running":
            return p
        time.sleep(0.4)
    raise TimeoutError("Desain tidak selesai tepat waktu")


__all__ = ["ProjectError", "questions"]
