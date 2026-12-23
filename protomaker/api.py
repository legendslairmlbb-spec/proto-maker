"""API lokal dan penyaji situs. Hanya menerima permintaan dari komputer ini."""

from __future__ import annotations

import io
import json
import os
import re
import subprocess
import sys
import zipfile
from pathlib import Path
from typing import Any, Literal

from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import FileResponse, JSONResponse, Response
from pydantic import BaseModel, Field, ValidationError

from . import __version__, config, db, hunt, llm, project
from .market import ai, apify, fit, jobs, photo, shops, store
from .market.features import extract
from .plan.planner import GROUPS, PlanError, options_for
from .project import ProjectError
from .registry import SOURCE_LABEL, TRUSTED, measures, registry
from .spec import schema
from .tools import CARD_DIR, IMAGE_DIR, STEP_DIR

DIST = config.ROOT / "web" / "dist"
EXTENSION = config.ROOT / "extension"
LOCAL = re.compile(r"^(localhost|127\.0\.0\.1|\[::1\])(:\d+)?$")
TYPES = {".step": "application/step", ".stl": "model/stl", ".dxf": "image/vnd.dxf", ".glb": "model/gltf-binary", ".ino": "text/plain; charset=utf-8", ".py": "text/plain; charset=utf-8", ".csv": "text/csv; charset=utf-8", ".svg": "image/svg+xml", ".json": "application/json"}

app = FastAPI(title="Proto Maker", version=__version__, docs_url="/api/docs", redoc_url=None, openapi_url="/api/openapi.json")


@app.middleware("http")
async def guard(request: Request, call_next):
    """Tolak situs lain yang mencoba memakai server ini lewat browser pengguna (DNS rebinding dan CSRF)."""
    host = request.headers.get("host", "")
    if not LOCAL.match(host):
        return JSONResponse({"detail": "Host tidak diizinkan"}, 403)
    if request.method not in ("GET", "HEAD", "OPTIONS"):
        origin = request.headers.get("origin")
        bridge = request.url.path.startswith("/api/bridge/")
        ok = origin is None or re.sub(r"^https?://", "", origin) == host or (bridge and origin.startswith("chrome-extension://"))
        if not ok or (request.headers.get("sec-fetch-site") == "cross-site" and not bridge):
            return JSONResponse({"detail": "Permintaan dari situs lain ditolak"}, 403)
    response = await call_next(request)
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("Referrer-Policy", "no-referrer")
    response.headers.setdefault("Content-Security-Policy", "default-src 'self'; img-src 'self' data: blob: https:; style-src 'self' 'unsafe-inline'; connect-src 'self' blob:; worker-src 'self' blob:; script-src 'self' 'wasm-unsafe-eval'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'")
    return response


@app.exception_handler(ProjectError)
@app.exception_handler(PlanError)
@app.exception_handler(ValueError)
async def on_value_error(_r: Request, e: Exception):
    if isinstance(e, ValidationError):
        first = e.errors()[0]
        return JSONResponse({"detail": f"Isian “{'.'.join(map(str, first['loc']))}” tidak sah: {first['msg']}"}, 422)
    return JSONResponse({"detail": str(e)}, 400)


@app.exception_handler(KeyError)
async def on_key_error(_r: Request, e: KeyError):
    return JSONResponse({"detail": str(e.args[0]) if e.args else "Tidak ditemukan"}, 404)


@app.exception_handler(llm.LLMError)
async def on_llm_error(_r: Request, e: llm.LLMError):
    return JSONResponse({"detail": f"LLM: {e}"}, 502)


@app.exception_handler(apify.ApifyError)
async def on_apify_error(_r: Request, e: apify.ApifyError):
    return JSONResponse({"detail": str(e)}, 502)


# ------------------------------------------------------------------ umum
def _labels() -> dict[str, Any]:
    return {"functions": schema.FUNCTION_LABEL, "sources": schema.SOURCE_LABEL, "fabrication": schema.FABRICATION_LABEL, "pose": schema.POSE_LABEL, "environment": schema.ENV_LABEL, "dims_source": SOURCE_LABEL, "trusted": sorted(TRUSTED), "groups": GROUPS, "markets": store.MARKETS}


@app.get("/api/meta")
def meta() -> dict[str, Any]:
    return {"version": __version__, "labels": _labels(), "llm": {"enabled": llm.enabled(), "vision": llm.vision_enabled()}, "data_dir": str(config.DATA_DIR), "bridge": jobs.bridge_status()["connected"]}


# ------------------------------------------------------------------ proyek
class Idea(BaseModel):
    idea: str = Field(min_length=8, max_length=2000)


class SpecChange(BaseModel):
    change: dict[str, Any] = Field(default_factory=dict)
    answers: dict[str, str] | None = None


class SlotChoice(BaseModel):
    slot: str | None = None
    component_id: str | None = None
    cells: int | None = Field(default=None, ge=1, le=4)


class DesignRequest(BaseModel):
    request: str = Field(default="", max_length=1200)
    code: str | None = Field(default=None, max_length=200_000)
    reset_code: bool = False


class ShoppingChange(BaseModel):
    component_id: str
    listing_id: int | None = None
    lock: bool | None = None
    owned: bool | None = None


def _full(p: dict[str, Any]) -> dict[str, Any]:
    """Proyek lengkap untuk tampilan: ditambah ringkasan komponen, hal yang perlu perhatian, dan alamat berkas."""
    ids = {ln["component_id"] for ln in (p.get("plan") or {}).get("lines", [])} | {o for s in (p.get("plan") or {}).get("slots", []) for o in s["options"]} | {ln["component_id"] for ln in (p.get("design") or {}).get("lines", [])}
    out = dict(p)
    out["components"] = {cid: _component(registry.get(cid)) for cid in ids if registry.has(cid)}
    out["attention"] = project.attention(p)
    if p.get("plan"):
        plan = dict(p["plan"])
        plan["slots"] = [{**s, "availability": store.availability(s["component_id"], s["qty"]), "option_state": {o: store.availability(o, s["qty"]) for o in s["options"] if registry.has(o)}} for s in plan["slots"] if registry.has(s["component_id"])]
        from .circuit import diagram
        from .circuit.graph import from_dict
        out["plan"] = plan
        out["diagram"] = (p.get("design") or {}).get("diagram") if p["stage"] not in ("components", "design") and p.get("design") else diagram.to_svg(diagram.build(from_dict(p["plan"]["circuit"])))
    out["files_base"] = f"/files/{p['id']}/v{p['version']}/"
    out["hunt"] = hunt.status(p["id"])
    out["picks"] = project.picks(p)
    return out


def _component(c: dict[str, Any]) -> dict[str, Any]:
    keep = ("id", "class", "name", "short", "dims", "dims_source", "dims_ref", "measure", "mass_g", "price", "spec", "elec", "group", "keywords", "notes", "custom", "look", "alike")
    out = {k: c.get(k) for k in keep}
    out["image"] = f"/registry/gambar/{c['id']}.png" if (IMAGE_DIR / f"{c['id']}.png").exists() else None
    out["card"] = f"/registry/rujukan/{c['id']}.png" if (CARD_DIR / f"{c['id']}.png").exists() else out["image"]
    out["measures"] = measures(c)
    out["trusted"] = c["dims_source"] in TRUSTED
    out["mount"] = c["mount"]["type"]
    return out


@app.get("/api/projects")
def projects() -> list[dict[str, Any]]:
    return project.listing()


@app.post("/api/projects")
def create_project(body: Idea) -> dict[str, Any]:
    return _full(project.create(body.idea))


@app.get("/api/projects/{pid}")
def get_project(pid: str) -> dict[str, Any]:
    project.refresh_shopping(pid)                             # harga dan ukuran bisa berubah dari halaman lain atau dari pembaca toko
    return _full(project.load(pid))


@app.get("/api/projects/{pid}/job")
def get_job(pid: str) -> dict[str, Any]:
    p = project.load(pid)
    return {"stage": p["stage"], "job": p["job"], "version": p["version"], "updated": p["updated"]}


@app.patch("/api/projects/{pid}/spec")
def patch_spec(pid: str, body: SpecChange) -> dict[str, Any]:
    return _full(project.update_spec(pid, body.change, body.answers))


@app.post("/api/projects/{pid}/component")
def pick_component(pid: str, body: SlotChoice) -> dict[str, Any]:
    return _full(project.choose_component(pid, body.slot, body.component_id, body.cells))


@app.post("/api/projects/{pid}/substitute/{cid}")
def substitute(pid: str, cid: str) -> dict[str, Any]:
    return _full(project.substitute(pid, cid, "Stok habis di toko"))


@app.get("/api/projects/{pid}/savings")
def savings(pid: str) -> list[dict[str, Any]]:
    return project.savings(pid)


class Saving(BaseModel):
    fixed: dict[str, str]
    cells: int | None = Field(default=None, ge=1, le=4)


@app.post("/api/projects/{pid}/savings")
def apply_saving(pid: str, body: Saving) -> dict[str, Any]:
    return _full(project.apply_saving(pid, body.fixed, body.cells))


@app.post("/api/projects/{pid}/approve/{gate}")
def approve(pid: str, gate: str) -> dict[str, Any]:
    return _full(project.approve(pid, gate))


@app.post("/api/projects/{pid}/design")
def start_design(pid: str, body: DesignRequest) -> dict[str, Any]:
    note = "Kode desain diubah manual" if body.code is not None else "Kembali ke kode desain bawaan" if body.reset_code else "Desain dibuat ulang"
    return _full(project.start_design(pid, request=body.request.strip(), code=body.code, reset_code=body.reset_code, note=note))


@app.post("/api/projects/{pid}/cancel")
def cancel(pid: str) -> dict[str, Any]:
    return _full(project.cancel(pid))


@app.post("/api/projects/{pid}/restore/{version}")
def restore(pid: str, version: int) -> dict[str, Any]:
    return _full(project.restore(pid, version))


@app.post("/api/projects/{pid}/shopping")
def shopping(pid: str, body: ShoppingChange) -> dict[str, Any]:
    lock = (body.component_id, body.listing_id) if body.lock is not None else None
    if body.lock is False:
        lock = (body.component_id, None)
    own = (body.component_id, body.owned) if body.owned is not None else None
    return _full(project.shopping(pid, lock=lock, own=own))


class Check(BaseModel):
    force: bool = False


@app.post("/api/projects/{pid}/check")
def check(pid: str, body: Check) -> dict[str, Any]:
    """Cari semua barang proyek (Shopee, Tokopedia, lalu toko lain), lalu cocokkan yang terpilih dengan gambar."""
    return hunt.start(pid, force=body.force)


@app.get("/api/projects/{pid}/check")
def check_status(pid: str) -> dict[str, Any] | None:
    project.load(pid)
    return hunt.status(pid)


@app.post("/api/projects/{pid}/check/stop")
def check_stop(pid: str) -> dict[str, bool]:
    hunt.stop(pid)
    return {"ok": True}


class Fit(BaseModel):
    component_id: str
    listing_id: int
    action: Literal["look", "same", "diff", "clear", "adopt"]


@app.post("/api/projects/{pid}/fit")
def set_fit(pid: str, body: Fit) -> dict[str, Any]:
    """Kecocokan satu barang dengan gambar: periksa fotonya, pastikan sendiri, atau samakan gambar dengan barangnya."""
    project.load(pid)
    found = next((r for r in store.candidates(body.component_id) if r["id"] == body.listing_id), None)
    if found is None:
        raise KeyError("Barang ini tidak ditemukan untuk komponen itu")
    if body.action == "look":
        photo.look(body.component_id, body.listing_id, again=True)
    elif body.action == "adopt":
        new = {r["key"]: r["got"] for r in (found["size"] or {}).get("rows", []) if not r["alt"]}
        if not new:
            raise ValueError("Penjual tidak menulis ukurannya, jadi tidak ada yang bisa dipakai. Ukur barangnya lalu isi di halaman Komponen.")
        now = {m["key"]: m["mm"] for m in measures(registry.get(body.component_id))}
        store.set_dims(body.component_id, {**now, **new}, source="listing", ref=f"{found['marketplace_name']}: {found['title']}")
    else:
        fit.decide(body.listing_id, body.component_id, {"same": True, "diff": False, "clear": None}[body.action])
        if body.action == "diff" and project.load(pid)["locked"].get(body.component_id) == body.listing_id:
            project.shopping(pid, lock=(body.component_id, None))      # barang yang dinyatakan beda tidak boleh tetap terkunci
    project.refresh_shopping(pid)
    return _full(project.load(pid))


@app.post("/api/projects/{pid}/check-shops")
def check_shops(pid: str) -> dict[str, Any]:
    p = project.load(pid)
    lines = (p.get("design") or {}).get("lines") or (p.get("plan") or {}).get("lines") or []
    return jobs.enqueue_shop_search([ln for ln in lines if not ln["component_id"].startswith("filament")])


@app.delete("/api/projects/{pid}")
def delete_project(pid: str) -> dict[str, bool]:
    project.delete(pid)
    return {"ok": True}


def _inside(base: Path, rel: str) -> Path:
    base = base.resolve()
    path = (base / rel).resolve()
    if base not in path.parents or not path.is_file():
        raise HTTPException(404, "Berkas tidak ditemukan")
    return path


@app.get("/files/{pid}/v{version}/{rel:path}")
def file(pid: str, version: int, rel: str, download: bool = False) -> FileResponse:
    p = project.load(pid)
    path = _inside(project.folder(p, version), rel)
    name = f"{project.slug(p['name'])}-v{version}-{path.name}" if download else None
    return FileResponse(path, media_type=TYPES.get(path.suffix.lower()), filename=name, headers={"Cache-Control": "no-cache"})


@app.get("/api/projects/{pid}/zip")
def zip_version(pid: str, version: int | None = None) -> Response:
    p = project.load(pid)
    n = version or p["version"]
    base = project.folder(p, n)
    if not n or not base.exists():
        raise HTTPException(404, "Belum ada berkas untuk diunduh")
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for f in sorted(base.rglob("*")):
            if f.is_file() and f.name not in ("proyek.json", "tampilan.glb"):
                z.write(f, f"{project.slug(p['name'])}-v{n}/{f.relative_to(base).as_posix()}")
    return Response(buf.getvalue(), media_type="application/zip", headers={"Content-Disposition": f'attachment; filename="{project.slug(p["name"])}-v{n}.zip"'})


# ------------------------------------------------------------------ registry
@app.get("/api/registry")
def registry_list() -> list[dict[str, Any]]:
    used: dict[str, dict[str, Any]] = {}
    for r in db.rows("SELECT m.component_id AS cid, SUM(m.status='accept') AS ok, SUM(m.status='review') AS maybe, MAX(l.last_checked) AS at, MIN(CASE WHEN m.status='accept' THEN l.price END) AS low FROM matches m JOIN listings l ON l.id=m.listing_id GROUP BY m.component_id"):
        used[r["cid"]] = r
    return [{**_component(c), "listings": (used.get(c["id"]) or {}).get("ok") or 0, "review": (used.get(c["id"]) or {}).get("maybe") or 0, "last_checked": (used.get(c["id"]) or {}).get("at")} for c in registry.all()]


@app.get("/api/registry/{cid}")
def registry_get(cid: str) -> dict[str, Any]:
    c = registry.get(cid)
    return {**_component(c), "pins": c["pins"], "mount_detail": c["mount"], "match": c["match"], "original_dims": registry.original_dims(cid), "candidates": [{**_listing(r), "fit": fit.of(c, r)} for r in store.candidates(cid)], "availability": store.availability(cid),
            "similar": [o["id"] for o in options_for("", c, schema.Spec(name="xx"))][:12] if c["class"] not in ("wire", "material") else []}


class Dims(BaseModel):
    w: float | None = None
    h: float | None = None
    d: float | None = None
    hole: float | None = None


@app.put("/api/registry/{cid}/dims")
def registry_dims(cid: str, body: Dims) -> dict[str, Any]:
    store.set_dims(cid, {k: v for k, v in body.model_dump().items() if v})
    return registry_get(cid)


class NewComponent(BaseModel):
    base_id: str
    name: str = Field(min_length=3, max_length=90)
    dims: Dims
    price: int = Field(default=0, ge=0, le=100_000_000)
    keyword: str = Field(default="", max_length=120)


@app.post("/api/registry")
def registry_add(body: NewComponent) -> dict[str, Any]:
    c = registry.clone(body.base_id, body.name, {k: v for k, v in body.dims.model_dump().items() if v}, body.price, body.keyword.strip())
    store.rematch_all()
    return registry_get(c["id"])


@app.delete("/api/registry/{cid}")
def registry_remove(cid: str) -> dict[str, bool]:
    used = project.using(cid)
    if used:
        raise ValueError(f"Masih dipakai proyek “{used[0]}”" + (f" dan {len(used) - 1} proyek lain" if len(used) > 1 else "") + ". Komponen ini baru bisa dihapus setelah proyek itu dihapus.")
    registry.remove_custom(cid)
    return {"ok": True}


@app.get("/api/registry/{cid}/step")
async def registry_step(cid: str) -> FileResponse:
    c = registry.get(cid)
    if not c["shape"]:
        raise HTTPException(404, "Komponen ini tidak punya bentuk 3D")
    path = STEP_DIR / f"{cid}.step"
    if c["dims_source"] in ("measured", "listing") or not path.exists():
        path = config.DATA_DIR / ".cache" / f"{cid}-{'x'.join(f'{v:g}' for v in (*c['dims'].values(), c['mount'].get('thread', 0)))}.step"
        if not path.exists():
            await run_in_threadpool(subprocess.run, [sys.executable, "-m", "protomaker.tools", "step", cid, str(path)], cwd=str(config.ROOT), timeout=90, check=True, capture_output=True)
    return FileResponse(path, media_type="application/step", filename=f"{cid}.step")


# ------------------------------------------------------------------ toko
def _listing(r: dict[str, Any]) -> dict[str, Any]:
    keep = ("id", "marketplace", "marketplace_name", "title", "shop", "city", "price", "price_before", "stock", "rating", "sold", "buy_url", "image", "last_checked", "pack", "min_order", "variant", "needs_variant", "confidence", "match_status", "method", "reasons", "issues", "flags", "unit_price", "preorder", "images")
    return {k: r.get(k) for k in keep}


@app.get("/api/market")
def market_status() -> dict[str, Any]:
    totals = {r["marketplace"]: r for r in db.rows("SELECT marketplace, COUNT(*) AS n, MAX(last_checked) AS at, SUM(stock IS NOT NULL) AS stocked FROM listings GROUP BY marketplace")}
    review = db.row("SELECT COUNT(*) AS n FROM matches WHERE status='review'")
    seen, lineup, limit = apify.status(), jobs.lineup(), config.settings()["apify"]["max_results"]
    shown = [k for k in store.MARKETS if k in lineup or k in totals]
    return {**jobs.bridge_status(), "markets": [{"id": k, "name": store.MARKETS[k], "listings": (totals.get(k) or {}).get("n", 0), "stocked": (totals.get(k) or {}).get("stocked", 0) or 0, "last_checked": (totals.get(k) or {}).get("at")} for k in shown],
            "review": review["n"], "settings": config.settings()["market"], "extension_dir": str(EXTENSION), "lineup": lineup, "searchable": len(_searchable()),
            "apify": {"keys": len(seen), "ready": sum(k["state"] == "ok" for k in seen), "cost": shops.cost(lineup[0], limit)}}


def _searchable() -> list[str]:
    return [c["id"] for c in registry.all() if c["class"] != "material"]


class MarketCheck(BaseModel):
    component_ids: list[str] = Field(default_factory=list, max_length=100)
    force: bool = False


@app.post("/api/market/check")
def market_check(body: MarketCheck) -> dict[str, int]:
    """Cari komponen secara berurutan di Shopee, Tokopedia, lalu toko lain."""
    ids = body.component_ids or _searchable()
    return jobs.seek([i for i in ids if registry.has(i)], force=body.force)


@app.post("/api/market/resume/{marketplace}")
def market_resume(marketplace: str) -> dict[str, Any]:
    jobs.resume(marketplace)
    return market_status()


@app.post("/api/market/cancel")
def market_cancel() -> dict[str, int]:
    return {"removed": jobs.cancel_all()}


@app.get("/api/market/listings")
def market_listings(q: str = "", marketplace: str = "", status: str = "", limit: int = Query(default=60, ge=1, le=300), offset: int = Query(default=0, ge=0)) -> dict[str, Any]:
    where, args = ["1=1"], []
    for w in q.lower().split()[:6]:
        where.append("LOWER(l.title || ' ' || COALESCE(l.shop,'')) LIKE ?")
        args.append(f"%{w}%")
    if marketplace in store.MARKETS:
        where.append("l.marketplace = ?")
        args.append(marketplace)
    if status in ("accept", "review"):
        where.append("EXISTS(SELECT 1 FROM matches m WHERE m.listing_id=l.id AND m.status=?)")
        args.append(status)
    elif status == "none":
        where.append("NOT EXISTS(SELECT 1 FROM matches m WHERE m.listing_id=l.id AND m.status IN ('accept','review'))")
    sql = " AND ".join(where)
    total = db.row(f"SELECT COUNT(*) AS n FROM listings l WHERE {sql}", tuple(args))["n"]
    out = []
    for r in db.rows(f"SELECT l.* FROM listings l WHERE {sql} ORDER BY l.last_checked DESC, l.id LIMIT ? OFFSET ?", (*args, limit, offset)):
        best = db.row("SELECT component_id, confidence, status, method, detail FROM matches WHERE listing_id=? AND status!='reject' ORDER BY status='accept' DESC, confidence DESC LIMIT 1", (r["id"],))
        d = json.loads(best["detail"]) if best else {}
        out.append({"id": r["id"], "marketplace": r["marketplace"], "marketplace_name": store.MARKETS[r["marketplace"]], "title": r["title"], "shop": r["shop"], "city": r["city"], "price": r["price"], "stock": r["stock"], "rating": r["rating"], "sold": r["sold"], "buy_url": store.affiliate_url(r),
                    "last_checked": r["last_checked"], "gone": bool(r["gone"]), "match": {"component_id": best["component_id"], "name": registry.get(best["component_id"])["name"], "confidence": best["confidence"], "status": best["status"], "method": best["method"], "reasons": d.get("reasons", []), "issues": d.get("issues", [])} if best and registry.has(best["component_id"]) else None})
    return {"total": total, "items": out}


@app.get("/api/market/review")
def market_review(limit: int = Query(default=40, ge=1, le=200)) -> dict[str, Any]:
    """Listing yang belum bisa diputuskan mesin, dikelompokkan per komponen."""
    groups: dict[str, list[dict[str, Any]]] = {}
    n = db.row("SELECT COUNT(*) AS n FROM matches WHERE status='review'")["n"]
    for r in db.rows("SELECT DISTINCT component_id FROM matches WHERE status='review'"):
        if registry.has(r["component_id"]):
            items = [_listing(x) for x in store.candidates(r["component_id"]) if x["match_status"] == "review"]
            if items:
                groups[r["component_id"]] = items
    out, left = [], limit
    for cid, items in sorted(groups.items(), key=lambda kv: -len(kv[1])):
        if left <= 0:
            break
        out.append({"component": _component(registry.get(cid)), "items": items[:left]})
        left -= len(items)
    return {"total": n, "groups": out}


class Decision(BaseModel):
    listing_id: int
    component_id: str
    accept: bool


@app.post("/api/market/decide")
def market_decide(body: Decision) -> dict[str, bool]:
    store.decide(body.listing_id, body.component_id, body.accept)
    return {"ok": True}


@app.post("/api/market/ai-review/{cid}")
def market_ai(cid: str) -> dict[str, int]:
    return ai.review(cid)


@app.get("/api/market/history/{listing_id}")
def market_history(listing_id: int) -> list[dict[str, Any]]:
    return db.rows("SELECT at, price, stock FROM price_history WHERE listing_id=? ORDER BY at", (listing_id,))


@app.get("/api/market/read-title")
def read_title(title: str = Query(min_length=3, max_length=300)) -> dict[str, Any]:
    """Uji pencocokan satu judul: ciri yang terbaca dan komponen yang paling mirip."""
    from .market.resolve import resolve
    f = extract(title)
    return {"features": {k: v for k, v in vars(f).items() if v not in (None, [], {}, set(), "")} if hasattr(f, "__dict__") else str(f), "matches": [{**m.as_dict(), "name": registry.get(m.component_id)["name"]} for m in resolve(title, registry.all(), 3)]}


# ------------------------------------------------------------------ jembatan ekstensi
class BridgeHello(BaseModel):
    version: str = Field(default="", max_length=20)


@app.post("/api/bridge/next")
def bridge_next(body: BridgeHello) -> dict[str, Any]:
    return jobs.next_job(body.version)


@app.post("/api/bridge/result/{job_id}")
async def bridge_result(job_id: int, request: Request) -> dict[str, Any]:
    raw = await request.body()
    if len(raw) > 3_000_000:
        raise HTTPException(413, "Hasil terlalu besar")
    data = json.loads(raw)
    if not isinstance(data, dict):
        raise HTTPException(422, "Format hasil salah")
    return await run_in_threadpool(jobs.finish, job_id, data)


@app.get("/api/bridge/ping")
def bridge_ping() -> dict[str, str]:
    return {"app": "proto-maker", "version": __version__}


# ------------------------------------------------------------------ pengaturan
def _public(s: dict[str, Any]) -> dict[str, Any]:
    s = json.loads(json.dumps(s))
    for part in ("llm", "vision"):
        s[part]["has_key"] = bool(s[part].pop("api_key", ""))
    s["vision"]["ready"] = llm.vision_enabled()
    s["apify"].update(keys=apify.status(), from_env=bool(os.environ.get("APIFY_KEYS")), shops=[{"id": k, "name": v["name"], "abroad": bool(v.get("abroad"))} for k, v in shops.SHOPS.items() if not v.get("first")])
    return s


@app.get("/api/settings")
def get_settings() -> dict[str, Any]:
    return _public(config.settings())


class SettingsPatch(BaseModel):
    printer: dict[str, Any] | None = None
    laser: dict[str, Any] | None = None
    cost: dict[str, Any] | None = None
    market: dict[str, Any] | None = None
    energy: dict[str, Any] | None = None
    apify: dict[str, Any] | None = None
    llm: dict[str, Any] | None = None
    vision: dict[str, Any] | None = None


LIMITS = {
    ("printer", "nozzle"): (0.2, 1.2, "Nosel"), ("printer", "clearance"): (0.05, 1.0, "Kelonggaran"), ("printer", "hole_comp"): (0.0, 0.8, "Koreksi lubang"),
    ("laser", "thickness"): (2.0, 6.0, "Tebal lembar"), ("laser", "kerf"): (0.0, 0.5, "Lebar potongan laser"),
    ("cost", "shipping_per_store"): (0, 200_000, "Ongkir per toko"), ("cost", "print_waste"): (1.0, 2.0, "Faktor sisa cetak"),
    ("market", "cache_hours"): (1, 720, "Umur harga"), ("market", "delay_s"): (3, 120, "Jeda antar halaman"), ("market", "max_results"): (5, 60, "Jumlah hasil"), ("apify", "max_results"): (5, 60, "Jumlah hasil per barang"), ("energy", "sun_hours"): (1.0, 8.0, "Jam matahari puncak"),
}


def _angka(v: float) -> str:
    """Angka dengan tanda desimal Indonesia, misalnya 0,2 dan 200.000."""
    return f"{v:,.6g}".replace(",", "_").replace(".", ",").replace("_", ".")


@app.put("/api/settings")
def put_settings(body: SettingsPatch) -> dict[str, Any]:
    patch = body.model_dump(exclude_none=True)
    for (a, b), (lo, hi, label) in LIMITS.items():
        if a in patch and b in patch[a]:
            v = float(patch[a][b])
            if not lo <= v <= hi:
                raise ValueError(f"{label} harus antara {_angka(lo)} dan {_angka(hi)}")
            patch[a][b] = v if isinstance(config.DEFAULTS[a][b], float) else int(v)
    for a, n in (("printer", 3), ("laser", 2)):
        if a in patch and "bed" in patch[a]:
            bed = [float(x) for x in patch[a]["bed"]][:n]
            if len(bed) != n or any(not 80 <= x <= 2000 for x in bed):
                raise ValueError("Ukuran meja kerja harus antara 80 dan 2000 mm")
            patch[a]["bed"] = bed
    if "printer" in patch and patch["printer"].get("material") not in (None, "PLA", "PETG"):
        raise ValueError("Bahan cetak yang didukung: PLA atau PETG")
    for part, first in (("llm", "none"), ("vision", "llm")):
        if part not in patch:
            continue
        x = {k: v for k, v in patch[part].items() if k in config.DEFAULTS[part]}
        if x.get("provider") not in (None, first, "openai", "anthropic"):
            raise ValueError("Penyedia LLM tidak dikenal")
        if x.get("base_url") and not re.match(r"^https?://", x["base_url"]):
            raise ValueError("Alamat LLM harus diawali http:// atau https://")
        if x.get("api_key") == "":
            x.pop("api_key")                                  # kosong berarti tidak diubah
        elif "api_key" in x and x["api_key"] is None:
            x["api_key"] = ""
        patch[part] = x
    if "apify" in patch:
        patch["apify"] = _apify_patch(patch["apify"])
    known = {k: {q: v for q, v in d.items() if q in config.DEFAULTS[k]} for k, d in patch.items()}
    config.save_settings(known)
    if "keys" in known.get("apify", {}) and apify.ready() and "apify" in jobs.paused():
        jobs.resume("apify")                                  # key baru: antrean yang tertahan langsung jalan lagi
    return _public(config.settings())


def _apify_patch(x: dict[str, Any]) -> dict[str, Any]:
    """`add`: key baru dipisah koma, jumlahnya bebas. `remove`: sidik key yang dihapus. Key lama tidak pernah dikirim ke situs."""
    out = {k: x[k] for k in ("max_results", "others") if k in x}
    if any(k not in shops.SHOPS or shops.SHOPS[k].get("first") for k in out.get("others", [])):
        raise ValueError("Toko lain yang dipilih tidak dikenal")
    if "add" in x or "remove" in x:
        if os.environ.get("APIFY_KEYS"):
            raise ValueError("Key Apify diatur lewat APIFY_KEYS di berkas .env, jadi ubah di sana.")
        new = apify.parse_keys(str(x.get("add") or ""))
        for n, k in enumerate(new, 1):
            if not re.fullmatch(r"[A-Za-z0-9_\-]{16,200}", k):
                raise ValueError(f"Key ke-{n} bentuknya bukan key Apify. Key diawali apify_api_ dan bisa disalin dari Apify Console, menu Settings, bagian API & Integrations.")
        gone = set(x.get("remove") or [])
        out["keys"] = ",".join(dict.fromkeys([k for k in apify.keys() if apify.key_id(k) not in gone] + new))
    return out


@app.post("/api/apify/check")
def apify_check() -> list[dict[str, Any]]:
    """Tanya Apify keadaan dan sisa kredit tiap key. Tidak memakai kredit."""
    got = apify.check()
    if apify.ready() and "apify" in jobs.paused():
        jobs.resume("apify")
    return got


@app.post("/api/llm/test")
def llm_test() -> dict[str, Any]:
    return llm.test()


@app.post("/api/vision/test")
def vision_test() -> dict[str, Any]:
    """Minta model menyebut benda di satu kartu komponen, untuk memastikan ia memang bisa melihat gambar."""
    return llm.test([(CARD_DIR / "fan-80x25-5v.png").read_bytes()])


# ------------------------------------------------------------------ berkas statis dan situs
@app.get("/registry/gambar/{name}")
def registry_image(name: str) -> FileResponse:
    return FileResponse(_inside(IMAGE_DIR, name), media_type="image/png", headers={"Cache-Control": "max-age=86400"})


@app.get("/registry/rujukan/{name}")
def registry_card(name: str) -> FileResponse:
    return FileResponse(_inside(CARD_DIR, name), media_type="image/png", headers={"Cache-Control": "max-age=86400"})


@app.get("/{rel:path}")
def site(rel: str) -> Response:
    if rel.startswith(("api/", "files/")):
        raise HTTPException(404, "Alamat tidak ditemukan")
    index = DIST / "index.html"
    if rel:
        path = (DIST / rel).resolve()
        if DIST.resolve() in path.parents and path.is_file():
            cache = "max-age=31536000, immutable" if rel.startswith("assets/") else "no-cache"
            return FileResponse(path, headers={"Cache-Control": cache})
        if "." in rel.rsplit("/", 1)[-1]:
            raise HTTPException(404, "Berkas tidak ditemukan")
    if not index.exists():
        return Response("Situs belum dibangun. Jalankan: cd web && npm install && npm run build", 503, media_type="text/plain; charset=utf-8")
    return FileResponse(index, headers={"Cache-Control": "no-cache"})
