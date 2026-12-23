"""Klien Apify: menjalankan scraper siap pakai (Actor) lalu mengambil hasilnya.

Daftar key dipakai berurutan dan jumlahnya tidak dibatasi. Key yang ditolak atau
kreditnya habis dilewati, dan keadaannya diingat supaya pencarian berikutnya
langsung mulai dari key yang masih hidup. Yang disimpan di database hanya sidik
key, bukan key-nya.

Galat milik scraper (hilang, berubah format, diblokir toko) dibedakan dari galat
milik key, karena mengganti key tidak akan menolong.
"""

from __future__ import annotations

import hashlib
import re
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import datetime
from functools import cache
from typing import Any, Callable

import httpx

from .. import config, db

BASE = "https://api.apify.com/v2"
PAUSES = (2.0, 6.0)          # jeda sebelum mencoba lagi dengan key yang sama
RUN_LIMIT_S = 300            # scraper yang lebih lama dari ini dihentikan
POLL_S = 20
BUSY_S = 30                  # key yang sedang penuh dicoba lagi setelah ini
CRUMBS = 0.05                # sisa kredit di bawah ini dianggap habis (USD)

DONE = {"SUCCEEDED", "FAILED", "TIMED-OUT", "ABORTED"}
BUSY = {"actor-memory-limit-exceeded", "concurrent-runs-limit-exceeded", "rate-limit-exceeded"}
EMPTY = {"not-enough-usage-to-run-paid-actor", "limit-reached", "no-payment-method-available"}
GONE = {"actor-not-found", "record-not-found", "record-or-token-not-found", "actor-disabled", "public-actor-disabled"}
# Berlaku untuk pasangan akun dan scraper: key-nya sendiri sehat.
PAIR = {
    "actor-is-not-rented": "harus disewa dulu di Apify",
    "apify-plan-required-to-use-paid-actor": "hanya untuk akun Apify berbayar",
    "full-permission-actor-not-approved": "harus disetujui dulu di Apify Console",
    "elevated-permissions-needed": "butuh key dengan izin lebih luas",
    "insufficient-permissions": "butuh key dengan izin lebih luas",
}


class ApifyError(RuntimeError):
    """Pesannya ditampilkan apa adanya."""


class NoKey(ApifyError):
    """Tidak ada key yang bisa dipakai sekarang."""


class ActorError(ApifyError):
    """Scraper-nya yang bermasalah; key lain tidak akan menolong."""

    def __init__(self, text: str, kind: str = "") -> None:
        super().__init__(text)
        self.kind = kind


class NetError(ApifyError):
    """Apify tidak bisa dihubungi."""


class Stopped(ApifyError):
    """Dihentikan pengguna."""


class _KeyFault(Exception):
    def __init__(self, state: str, text: str, wait: float | None = None) -> None:
        super().__init__(text)
        self.state, self.text, self.wait = state, text, wait


class _PairFault(Exception):
    pass


@dataclass
class Result:
    rows: list[dict[str, Any]]
    status: str
    key_hint: str
    cost: float | None = None


# ------------------------------------------------------------------ daftar key dan keadaannya
def parse_keys(text: str) -> list[str]:
    return list(dict.fromkeys(k for k in re.split(r"[\s,;]+", text or "") if k))


def keys() -> list[str]:
    return parse_keys(config.settings()["apify"]["keys"])


def key_id(key: str) -> str:
    return hashlib.sha256(key.encode()).hexdigest()[:16]


def hint(key: str) -> str:
    if len(key) < 12:
        return "…" + key[-2:]
    return ("apify_api_" if key.startswith("apify_api_") else "") + "…" + key[-4:]


_lock = threading.Lock()


def _states() -> dict[str, dict[str, Any]]:
    return db.get_meta("apify") or {}


def _remember(found: dict[str, dict[str, Any]]) -> None:
    with _lock:
        db.set_meta("apify", {**_states(), **found})


def _usable(s: dict[str, Any] | None) -> bool:
    return not s or s["state"] == "ok" or bool(s.get("until") and s["until"] <= db.now())


def ready_keys() -> list[str]:
    known = _states()
    return [k for k in keys() if _usable(known.get(key_id(k)))]


def ready() -> bool:
    return bool(ready_keys())


def status() -> list[dict[str, Any]]:
    """Keadaan tiap key sesuai urutan pemakaiannya, tanpa key aslinya."""
    known, out, first = _states(), [], True
    for k in keys():
        s = known.get(key_id(k)) or {}
        usable = _usable(s)
        out.append({"id": key_id(k), "hint": hint(k), "state": "ok" if usable else s["state"], "text": "" if usable else s.get("text", ""), "until": None if usable else s.get("until"),
                    "name": s.get("name"), "left": s.get("left"), "limit": s.get("limit"), "checked": s.get("checked"), "active": usable and first})
        first = first and not usable
    return out


def _summary() -> str:
    all_keys = status()
    if not all_keys:
        return "Key Apify belum diisi. Tambahkan di halaman Pengaturan."
    count = lambda *names: sum(s["state"] in names for s in all_keys)      # noqa: E731
    parts = [f"{n} {text}" for n, text in ((count("empty"), "kreditnya habis"), (count("bad"), "ditolak"), (count("denied"), "tidak diizinkan"), (count("busy"), "sedang penuh")) if n]
    back = min((s["until"] for s in all_keys if s["state"] == "empty" and s["until"]), default=None)
    when = f" Kredit paling cepat terisi lagi {datetime.fromtimestamp(back):%d/%m/%Y}." if back else ""
    return f"Tidak ada key Apify yang bisa dipakai: {', '.join(parts)}.{when}"


# ------------------------------------------------------------------ satu permintaan
@cache
def _http() -> httpx.Client:
    """Satu klien untuk semua thread, supaya sertifikat tidak dimuat ulang di setiap permintaan."""
    return httpx.Client(limits=httpx.Limits(max_connections=20))


def _call(method: str, path: str, key: str, *, params: dict | None = None, body: Any = None, timeout: float = 45) -> Any:
    r: httpx.Response | None = None
    for pause in (*PAUSES, None):
        try:
            r = _http().request(method, BASE + path, params=params, json=body, headers={"Authorization": f"Bearer {key}"}, timeout=timeout)
        except (httpx.ConnectError, httpx.ConnectTimeout):
            r = None
        except httpx.HTTPError:
            if method != "GET":                               # mungkin sudah sampai di Apify; mengulang bisa menagih dua kali
                raise NetError("Sambungan ke Apify terputus sebelum ada jawaban.") from None
            r = None
        if r is not None and r.status_code != 429 and r.status_code < 500:
            break
        if pause is None:
            break
        asked = r.headers.get("Retry-After", "") if r is not None else ""
        time.sleep(min(30.0, float(asked)) if asked.isdigit() else pause)
    if r is None:
        raise NetError("Apify tidak bisa dihubungi. Periksa sambungan internet.")
    try:
        data = r.json()
    except ValueError:
        data = None
    if r.status_code < 400:
        if data is None:
            raise NetError("Jawaban Apify tidak bisa dibaca.")
        return data
    err = (data.get("error") if isinstance(data, dict) else None) or {}
    raise _fault(r.status_code, str(err.get("type") or ""), str(err.get("message") or "")[:200])


def _fault(code: int, kind: str, text: str) -> Exception:
    if code == 401:
        return _KeyFault("bad", "Key ditolak Apify. Mungkin salah salin atau sudah dicabut.")
    if code == 429 or kind in BUSY:
        return _KeyFault("busy", "Akun ini sedang penuh.", BUSY_S)
    if kind in PAIR:
        return _PairFault(PAIR[kind])
    if code == 402 or kind in EMPTY:
        return _KeyFault("empty", "Kredit bulan ini habis.")
    if code == 404 or kind in GONE:
        return ActorError("tidak ditemukan di Apify", kind)
    if code == 403:
        return _KeyFault("denied", text or "Akun ini tidak diizinkan.")
    if code >= 500:
        return NetError(f"Apify sedang bermasalah (HTTP {code}).")
    return ActorError(f"menolak permintaan: {text or kind or code}", kind)


# ------------------------------------------------------------------ kredit dan pemeriksaan
def _usage(key: str) -> dict[str, Any]:
    d = _call("GET", "/users/me/limits", key)["data"]
    limit, used = float(d["limits"]["maxMonthlyUsageUsd"]), float(d["current"]["monthlyUsageUsd"])
    renew = datetime.fromisoformat(d["monthlyUsageCycle"]["endAt"].replace("Z", "+00:00")).timestamp()
    return {"limit": limit, "left": max(0.0, limit - used), "renew": renew}


def _mark(key: str, f: _KeyFault) -> None:
    s: dict[str, Any] = {"state": f.state, "text": f.text, "at": db.now(), "until": db.now() + f.wait if f.wait else None}
    if f.state == "empty":
        s["until"] = db.now() + 6 * 3600
        try:
            u = _usage(key)
            s.update(limit=u["limit"], left=u["left"], until=u["renew"] if u["left"] < CRUMBS else db.now() + 1800)
        except (ApifyError, _KeyFault, _PairFault, KeyError, TypeError, ValueError):
            pass
    old = _states().get(key_id(key)) or {}
    _remember({key_id(key): {**{k: old.get(k) for k in ("name", "left", "limit", "checked")}, **s}})


def _probe(key: str) -> dict[str, Any]:
    now = db.now()
    try:
        name = str((_call("GET", "/users/me", key).get("data") or {}).get("username") or "")
        out: dict[str, Any] = {"state": "ok", "text": "", "until": None, "name": name, "at": now, "checked": now}
        try:
            u = _usage(key)
            out.update(limit=u["limit"], left=u["left"])
            if u["left"] < CRUMBS:
                out.update(state="empty", text="Kredit bulan ini habis.", until=u["renew"])
        except (_PairFault, KeyError, TypeError, ValueError):
            pass                                              # key berizin terbatas boleh dipakai walau sisa kreditnya tidak terbaca
        return out
    except _KeyFault as f:
        return {"state": f.state, "text": f.text, "until": now + f.wait if f.wait else None, "at": now, "checked": now}
    except _PairFault:
        return {"state": "ok", "text": "", "until": None, "at": now, "checked": now}


def check() -> list[dict[str, Any]]:
    """Tanya Apify keadaan semua key. Tidak memakai kredit."""
    listed = keys()
    if listed:
        with ThreadPoolExecutor(max_workers=8) as pool:
            _remember(dict(zip(map(key_id, listed), pool.map(_probe, listed))))
    return status()


# ------------------------------------------------------------------ menjalankan scraper
def run(actor: str, payload: dict[str, Any], *, limit: int, cap: float | None = 1.0, stop: Callable[[], bool] | None = None) -> Result:
    """Jalankan satu scraper sampai selesai. Key dicoba berurutan sampai ada yang berhasil."""
    pair = ""
    for _ in range(3):
        for key in ready_keys():
            try:
                return _run_with(key, actor, payload, limit, cap, stop)
            except _KeyFault as f:
                _mark(key, f)
            except _PairFault as f:
                pair = str(f)
        busy = [s["until"] - db.now() for s in status() if s["state"] == "busy" and s["until"]]
        if pair or not busy or min(busy) > 90:
            break
        _sleep(max(0.0, min(busy)) + 0.1, stop)
    if pair:
        raise ActorError(f"Scraper {actor} {pair}.")
    raise NoKey(_summary())


def _sleep(seconds: float, stop: Callable[[], bool] | None) -> None:
    end = time.monotonic() + seconds
    while (left := end - time.monotonic()) > 0:
        if stop and stop():
            raise Stopped("Dihentikan.")
        time.sleep(min(0.5, left))


def _run_with(key: str, actor: str, payload: dict[str, Any], limit: int, cap: float | None, stop: Callable[[], bool] | None) -> Result:
    params: dict[str, Any] = {"maxItems": limit, "timeout": RUN_LIMIT_S}
    path = f"/actors/{actor.replace('/', '~')}/runs"
    try:
        try:
            started = _call("POST", path, key, params={**params, "maxTotalChargeUsd": cap} if cap else params, body=payload)["data"]
        except ActorError as e:
            if not cap or not e.kind.startswith("max-total-charge-usd"):
                raise
            started = _call("POST", path, key, params=params, body=payload)["data"]
        done = _wait(key, started["id"], stop)
        rows = _call("GET", f"/datasets/{done.get('defaultDatasetId') or started['defaultDatasetId']}/items", key, params={"format": "json", "clean": "true", "limit": max(20, limit * 2)})
    except ActorError as e:
        raise ActorError(f"Scraper {actor} {e}.", e.kind) from None
    rows = [r for r in rows if isinstance(r, dict)] if isinstance(rows, list) else []
    if done["status"] != "SUCCEEDED" and not rows:
        try:
            broke = _usage(key)["left"] < CRUMBS
        except (ApifyError, _KeyFault, _PairFault, KeyError, TypeError, ValueError):
            broke = False
        if broke:
            raise _KeyFault("empty", "Kredit bulan ini habis.")
        why = str(done.get("statusMessage") or "").strip()[:200] or {"TIMED-OUT": "terlalu lama", "ABORTED": "dihentikan Apify"}.get(done["status"], "tanpa keterangan")
        raise ActorError(f"Scraper {actor} gagal: {why}.", done["status"])
    return Result(rows, done["status"], hint(key), done.get("usageTotalUsd"))


def _wait(key: str, run_id: str, stop: Callable[[], bool] | None) -> dict[str, Any]:
    end = time.monotonic() + RUN_LIMIT_S + 60
    while True:
        asked = time.monotonic()
        r = _call("GET", f"/actor-runs/{run_id}", key, params={"waitForFinish": POLL_S}, timeout=POLL_S + 30)["data"]
        if r["status"] in DONE:
            return r
        halted = bool(stop and stop())
        if halted or time.monotonic() > end:
            try:
                r = _call("POST", f"/actor-runs/{run_id}/abort", key)["data"]
            except (ApifyError, _KeyFault, _PairFault, KeyError, TypeError):
                pass
            if halted:
                raise Stopped("Dihentikan.")
            return {**r, "status": "TIMED-OUT"}
        time.sleep(max(0.0, PAUSES[0] - (time.monotonic() - asked)))
