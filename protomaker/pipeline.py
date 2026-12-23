"""Satu putaran penuh dari komponen yang disetujui sampai semua berkas keluaran.

Dipanggil di proses terpisah (lihat worker.py) supaya situs tetap responsif dan
kernel CAD yang macet tidak menjatuhkan server.
"""

from __future__ import annotations

import csv
import io
import shutil
import time
from datetime import datetime
from pathlib import Path
from typing import Any, Callable

from . import llm
from .cad import critic
from .cad.assembly import pieces as make_pieces
from .cad.coder import revise
from .cad.drawing import drawings
from .cad.engine import Design, DesignError, design
from .cad.export import images, laser_dxf, solids, step_images, viewer, write_json
from .cad.sheet import write_dxf, write_pdf
from .circuit import diagram
from .circuit.graph import from_dict
from .output import bom as bom_mod
from .output import firmware as fw
from .output import guide as guide_mod
from .output import report
from .output.wires import wire_list
from .plan.planner import PlanError, plan as make_plan
from .registry import SOURCE_LABEL, registry, sizes_of
from .spec.schema import FABRICATION_LABEL, FUNCTION_LABEL, Spec

MAX_CRITIC = 2
MONTH = ("Jan", "Feb", "Mar", "Apr", "Mei", "Jun", "Jul", "Agu", "Sep", "Okt", "Nov", "Des")


def _date() -> str:
    t = datetime.now()
    return f"{t.day} {MONTH[t.month - 1]} {t.year}"


def run(job: dict[str, Any], say: Callable[[str], None] = lambda _t: None) -> dict[str, Any]:
    """`job`: {spec, plan, fixed, avoid, cells, code, request, folder, version, locked, owned, tweak}."""
    t0 = time.time()
    spec = Spec(**job["spec"])
    out = Path(job["folder"])
    if out.exists():
        shutil.rmtree(out)
    out.mkdir(parents=True)
    fixed, avoid = dict(job.get("fixed") or {}), set(job.get("avoid") or [])

    def replan(avoid: set[str] | None = None, cells: int | None = None) -> dict | None:
        """Ganti komponen karena tidak muat; pilihan pengguna untuk slot yang sama ikut dilepas."""
        block = set(avoid or ()) | set(job.get("avoid") or [])
        keep = {k: v for k, v in fixed.items() if v not in block}
        try:
            return make_plan(spec, fixed=keep, avoid=block, cells=cells or job.get("cells"))
        except PlanError:
            return None

    d = design(spec, job["plan"], tweak=job.get("tweak"), code=job.get("code"), replan=replan, on_step=say)
    rounds = list(d.rounds)
    notes: list[str] = []
    request = (job.get("request") or "").strip()
    if request:
        if not llm.enabled():
            raise DesignError("Perubahan bentuk lewat perintah butuh LLM. Atur dulu di halaman Pengaturan.", rounds)
        new, log = revise(d, request, say)
        rounds += log
        if new is None:
            last = log[-1]["failed"][0]["detail"] if log and log[-1]["failed"] else "tidak ada jawaban"
            raise DesignError(f"LLM belum berhasil membuat perubahan yang lolos pemeriksaan. Terakhir: {last}", rounds)
        d = new

    if llm.vision_enabled() and d.verdict["ok"]:
        for n in range(1, MAX_CRITIC + 1):
            say(f"Kritikus visual menilai render, putaran {n}")
            images(d, make_pieces(d.parts, d.placed, d.P, spec), out)
            try:
                c = critic.review(spec, out, d.verdict["checks"])
            except (llm.LLMError, OSError) as e:
                notes.append(f"Kritikus visual dilewati: {e}.")
                break
            d.critique = {**c, "round": n}
            rounds.append({"round": n, "changes": ["Penilaian visual"], "ok": c["verdict"] == "pass", "failed": [{"title": i["view"], "detail": i["problem"]} for i in c["issues"] if i["severity"] == "major"], "by": "critic"})
            if c["verdict"] == "pass" or n == MAX_CRITIC:
                break
            ask = "Fix these visual problems without breaking anything else: " + " ".join(f"({i['view']}) {i['fix'] or i['problem']}" for i in c["issues"] if i["severity"] == "major")
            new, log = revise(d, ask, say)
            rounds += log
            if new is None:
                notes.append("Kritikus visual menemukan masalah, tetapi perbaikan otomatisnya tidak lolos pemeriksaan. Lihat catatan verifikasi.")
                break
            d = new
    return _publish(job, d, rounds, notes, out, say, t0, fixed)


def _publish(job: dict[str, Any], d: Design, rounds: list[dict], notes: list[str], out: Path, say: Callable[[str], None], t0: float, fixed: dict[str, str]) -> dict[str, Any]:
    spec, P = d.spec, d.P
    laser = P["meta"]["method"] == "laser_cut"
    pcs = make_pieces(d.parts, d.placed, P, spec)
    say("Menulis berkas STEP dan STL" if not laser else "Menulis berkas STEP dan DXF laser")
    files = solids(d, out)
    model = viewer(pcs, out)
    extra: dict[str, float] = {}
    if laser:
        extra = laser_dxf(d, out / "potong" / "panel-laser.dxf")
        files.append({"path": "potong/panel-laser.dxf", "label": f"Panel laser, garis potong {extra['cut_m']:g} m".replace(".", ","), "kind": "DXF"})
    say("Membuat gambar render")
    shots = images(d, pcs, out)

    circuit = d.circuit
    centers = {}
    for c in d.placed:
        if c.solids:
            b = [s.bounding_box() for s in c.solids]
            centers[c.ref] = tuple((min(getattr(q.min, a) for q in b) + max(getattr(q.max, a) for q in b)) / 2 for a in ("X", "Y", "Z"))
    wires = wire_list(circuit, centers)
    nodes = [{"component_id": n.component_id, "slot": n.slot} for n in circuit.nodes.values()]
    lines = [dict(ln) for ln in d.plan["lines"]] + bom_mod.hardware(P, spec, nodes, wires, d.verdict["facts"]["prints"], extra.get("area_cm2", 0.0))
    slot_of = {ln["component_id"]: ln["slots"][0] for ln in d.plan["lines"]}
    bom = bom_mod.build(lines, spec, slot_of, job.get("locked"), set(job.get("owned") or []))

    say("Membuat gambar teknik")
    version = f"v{job['version']}"
    material = P["meta"]["material"] if not laser else f"akrilik {P['box']['t']:g} mm"
    meta = {"project": spec.name, "material": material, "tolerance": "Toleransi umum ±0,2" if not laser else "Toleransi umum ±0,2, garis potong pada berkas DXF laser sudah dikompensasi", "date": _date(), "version": version}
    sheets = drawings(spec, P, d.parts, d.placed, pcs, meta, {r["component_id"]: r["fit"] for r in bom["rows"] if r["fit"]})
    (out / "gambar-teknik").mkdir(parents=True, exist_ok=True)
    for name, s, _k in sheets:
        (out / "gambar-teknik" / f"{name}.svg").write_text(s.svg(), encoding="utf-8")
    write_pdf(out / "gambar-teknik" / "gambar-teknik.pdf", [s for _, s, _ in sheets], f"Gambar teknik {spec.name}")
    write_dxf(out / "gambar-teknik" / "gambar-teknik.dxf", [s for _, s, _ in sheets])
    files += [{"path": "gambar-teknik/gambar-teknik.pdf", "label": "Semua lembar gambar", "kind": "PDF"}, {"path": "gambar-teknik/gambar-teknik.dxf", "label": "Semua lembar gambar", "kind": "DXF"}]

    say("Menyusun panduan rakit dan daftar belanja")
    dia = diagram.build(circuit)
    sketch = fw.sketch(spec, circuit)
    g = guide_mod.build(spec, d.plan, circuit, P, list(d.parts), wires, d.verdict["facts"], sketch)
    step_images(g, pcs, out)

    f = d.verdict["facts"]
    pf = d.plan["validation"]["facts"]
    size = " × ".join(f"{x:.0f}" for x in f["size"]) + " mm"
    facts = [("Ukuran luar (lebar × tinggi × tebal)", size), ("Berat jadi", f"{f['mass_g']} g"), ("Cara buat", FABRICATION_LABEL[spec.fabrication] + ", " + material)]
    if pf.get("runtime_h"):
        facts.append(("Lama menyala sekali cas", f"{pf['runtime_h']:g} jam".replace(".", ",")))
    if f.get("print_hours") and not laser:
        facts.append(("Bahan dan waktu cetak", f"{f['print_mass_g']} g, sekitar {f['print_hours']:g} jam".replace(".", ",")))
    facts.append(("Versi", f"{version}, {_date()}"))
    report.write(out / "panduan-rakit.pdf", out, spec.name, version, spec.summary, bom, g, wires, dia, facts)
    files.append({"path": "panduan-rakit.pdf", "label": "Panduan rakit lengkap", "kind": "PDF"})
    if sketch:
        (out / "program").mkdir(exist_ok=True)
        (out / "program" / "program.ino").write_text(sketch["code"], encoding="utf-8")
        files.append({"path": "program/program.ino", "label": "Program awal mikrokontroler", "kind": "INO"})

    design_code = d.code
    (out / "desain.py").write_text(design_code, encoding="utf-8")
    write_json(out / "parameter.json", P)
    write_json(out / "spesifikasi.json", spec.model_dump())
    write_json(out / "komponen.json", {"pilihan": d.plan["choice"], "daftar": lines, "registry": {ln["component_id"]: registry.get(ln["component_id"]) for ln in lines}})
    write_json(out / "rangkaian.json", circuit.as_dict())
    write_json(out / "belanja.json", bom)
    (out / "belanja.csv").write_text(bom_mod.to_csv(bom), encoding="utf-8")
    (out / "kabel.csv").write_text(_wires_csv(wires), encoding="utf-8")
    write_json(out / "panduan.json", g)
    log = {"lulus": d.verdict["ok"], "putaran": rounds, "pemeriksaan": d.verdict["checks"], "kelistrikan": d.plan["validation"]["checks"], "kritik_visual": d.critique, "koreksi": d.tweak}
    write_json(out / "verifikasi.json", log)
    write_json(out / "substitusi.json", d.swaps)
    (out / "diagram-kabel.svg").write_text(diagram.to_svg(dia), encoding="utf-8")
    files += [{"path": "desain.py", "label": "Kode desain", "kind": "PY"}, {"path": "parameter.json", "label": "Parameter desain", "kind": "JSON"}, {"path": "diagram-kabel.svg", "label": "Diagram kabel", "kind": "SVG"},
              {"path": "belanja.csv", "label": "Daftar belanja", "kind": "CSV"}, {"path": "kabel.csv", "label": "Daftar potong kabel", "kind": "CSV"}, {"path": "verifikasi.json", "label": "Catatan verifikasi", "kind": "JSON"}]
    for x in files:
        x["bytes"] = (out / x["path"]).stat().st_size
    return {
        "ok": d.verdict["ok"], "checks": d.verdict["checks"], "counts": d.verdict["counts"], "facts": f, "rounds": rounds, "swaps": d.swaps, "critique": d.critique, "notes": notes, "tweak": d.tweak, "custom_code": d.custom,
        "plan": d.plan, "lines": lines, "slot_of": slot_of, "bom": bom, "wires": wires, "guide": g, "firmware": sketch, "diagram": diagram.to_svg(dia),
        "files": files, "model": model, "images": shots, "sheets": [{"path": f"gambar-teknik/{n}.svg", "title": s.title} for n, s, _ in sheets],
        "pieces": [{"name": p.name, "label": p.label, "kind": p.kind, **({"component_id": p.extra["component_id"]} if "component_id" in p.extra else {})} for p in pcs],
        "cut_x": next((float(r["at"][0]) for r in P["components"] if r["kind"] == "fan"), 0.0), "laser": extra or None, "seconds": round(time.time() - t0, 1), "functions": [FUNCTION_LABEL[x.kind] for x in spec.functions],
        "dims": {ln["component_id"]: sizes_of(registry.get(ln["component_id"])) for ln in lines if sizes_of(registry.get(ln["component_id"]))},
        "unverified": [{"component_id": m["component_id"], "name": m["name"], "source": m["source"]} for m in g["measure"]], "source_labels": SOURCE_LABEL,
    }


def _wires_csv(wires: list[dict[str, Any]]) -> str:
    buf = io.StringIO()
    w = csv.writer(buf, delimiter=";", lineterminator="\r\n")
    w.writerow(["No", "Dari", "Pin", "Ke", "Pin", "Jalur", "Warna saran", "AWG", "Panjang mm", "Catatan"])
    for x in wires:
        w.writerow([x["id"], x["from_label"], x["from"][1], x["to_label"], x["to"][1], x["net_name"], x["color_name"], "bawaan" if x["built_in"] else x["awg"], x["length_mm"], x["note"]])
    return "\ufeff" + buf.getvalue()


__all__ = ["run", "from_dict"]
