"""Satu putaran belanja untuk sebuah proyek: cari barangnya, pilih, lalu pastikan sama dengan yang digambar.

Barang terpilih dibuka halamannya (stok, deskripsi, foto), ukurannya dibandingkan
dengan gambar, dan bentuknya dinilai lewat vision adapter. Kalau beda, barang itu
disingkirkan dan pilihan berikutnya diperiksa dengan cara yang sama.
"""

from __future__ import annotations

import threading
import time
from typing import Any

from . import db, llm, project
from .market import apify, jobs, photo, shops, store
from .market.picker import choose
from .project import ProjectError
from .registry import measures, registry

ROUNDS = 4                   # pilihan yang diperiksa per barang sebelum menyerah
FRESH_S = 7 * 86400          # halaman produk yang dibaca dalam seminggu tidak dibuka lagi
CHROME_WAIT_S = 90           # ekstensi yang tidak menjawab selama ini dianggap mati

_lock = threading.Lock()
_live: dict[str, "Hunt"] = {}


class Hunt(threading.Thread):
    def __init__(self, pid: str, force: bool) -> None:
        super().__init__(daemon=True, name=f"cari-{pid}")
        self.pid, self.force, self.halt = pid, force, threading.Event()
        self.state: dict[str, Any] = {"state": "running", "phase": "search", "text": "Menyiapkan pencarian", "done": 0, "total": 0, "started": db.now(), "finished": None, "found": {}, "missing": [], "replaced": [], "notes": []}
        self._keep()

    # ------------------------------------------------------------ status
    def _keep(self, **more: Any) -> None:
        self.state = {**self.state, **more}
        db.set_meta(f"hunt:{self.pid}", self.state)

    def _note(self, text: str) -> None:
        if text not in self.state["notes"]:
            self._keep(notes=[*self.state["notes"], text][:6])

    def run(self) -> None:
        try:
            lines = self._lines()
            self._search([ln["component_id"] for ln in lines])
            if not self.halt.is_set():
                self._check(lines)
            self._keep(state="stopped" if self.halt.is_set() else "done", finished=db.now(), text="")
        except Exception as e:                                # noqa: BLE001  putaran yang gagal harus meninggalkan alasan yang bisa dibaca
            self._keep(state="failed", finished=db.now(), text=f"{type(e).__name__}: {e}" if not isinstance(e, (ValueError, KeyError, apify.ApifyError)) else str(e.args[0] if e.args else e))
        finally:
            try:
                project.refresh_shopping(self.pid)
            except KeyError:
                pass                                          # proyeknya dihapus di tengah jalan
            with _lock:
                if _live.get(self.pid) is self:
                    del _live[self.pid]

    def _lines(self) -> list[dict[str, Any]]:
        return [ln for ln in project.lines(project.load(self.pid)) if registry.has(ln["component_id"]) and registry.get(ln["component_id"])["keywords"] and registry.get(ln["component_id"])["class"] != "material"]

    # ------------------------------------------------------------ mencari
    def _search(self, ids: list[str]) -> None:
        self._keep(total=len(ids), text=f"Mencari {len(ids)} barang di {shops.NAMES[jobs.lineup()[0]]}")
        jobs.seek(ids, force=self.force)
        self._wait(ids, "search")
        found: dict[str, int] = {}
        missing = []
        for cid in ids:
            shop = self._where(cid)
            if shop:
                found[shop] = found.get(shop, 0) + 1
            else:
                missing.append(cid)
        self._keep(found=dict(sorted(found.items(), key=lambda kv: shops.rank(kv[0]))), missing=missing, done=len(ids))
        for x in jobs.paused().values():
            self._note(x["text"])

    @staticmethod
    def _where(cid: str) -> str | None:
        top = store.prefer([r for r in store.candidates(cid) if store.usable(r)])
        return top[0]["marketplace"] if top else None

    def _wait(self, keys: list[str], kind: str) -> None:
        """Tunggu tugas selesai sambil melaporkan kemajuannya."""
        column = "component_id" if kind == "search" else "query"
        marks = ",".join("?" * len(keys))
        idle_since = time.monotonic()
        while keys and not self.halt.is_set():
            left = db.rows(f"SELECT DISTINCT {column} AS k, marketplace, engine, status FROM jobs WHERE status IN ('queued','running') AND kind=? AND {column} IN ({marks})", (kind, *keys))
            if not left:
                return
            waiting = {x["k"] for x in left}
            now = "running" if any(x["status"] == "running" for x in left) else "queued"
            shop = shops.NAMES[max(left, key=lambda x: x["status"] == "running")["marketplace"]]
            self._keep(done=len(keys) - len(waiting), text=f"{'Mencari di' if kind == 'search' else 'Membuka halaman barang di'} {shop}")
            if now == "running" or any(x["engine"] == "apify" for x in left) or jobs.connected():
                idle_since = time.monotonic()
            elif time.monotonic() - idle_since > CHROME_WAIT_S:
                self._note("Pembaca toko di Chrome tidak menjawab. Buka Chrome, lalu ulangi pencariannya.")
                return
            self.halt.wait(0.3)

    # ------------------------------------------------------------ memeriksa barang terpilih
    def _check(self, lines: list[dict[str, Any]]) -> None:
        eyes = llm.vision_enabled()
        if not eyes:
            self._note("Bentuk belum diperiksa karena model vision belum diatur di halaman Pengaturan.")
        tried: dict[str, dict[str, Any]] = {}
        for _ in range(ROUNDS):
            picks = {cid: r for cid, r in self._picks(lines).items() if tried.get(cid, {}).get("id") != r["id"]}
            for cid, r in picks.items():
                if cid in tried:
                    old = next((x for x in store.candidates(cid) if x["id"] == tried[cid]["id"]), None)
                    why = "; ".join(f["text"] for f in (old or {}).get("flags", [])) or "Pilihan lain lebih murah setelah harganya diperbarui"
                    self._keep(replaced=[*self.state["replaced"], {"component_id": cid, "from": tried[cid]["title"], "to": r["title"], "why": why}])
            if not picks or self.halt.is_set():
                return
            tried.update(picks)
            self._keep(phase="check", done=0, total=len(picks))
            self._open([r for r in picks.values() if not r["detail_checked"] or db.now() - r["detail_checked"] > FRESH_S or (eyes and not r["look"] and photo.expired((r["images"] or [None])[0]))])
            if eyes:
                eyes = self._see(picks)

    def _picks(self, lines: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
        """Barang terpilih sekarang, hanya untuk komponen yang memengaruhi casing."""
        p = project.load(self.pid)
        chosen = choose([ln for ln in lines if ln["component_id"] not in p["owned"]], locked={k: int(v) for k, v in p["locked"].items()})
        return {ln["component_id"]: ln["listing"] for ln in chosen["lines"] if ln["listing"] and measures(registry.get(ln["component_id"]))}

    def _open(self, items: list[dict[str, Any]]) -> None:
        jobs.enqueue_stock_check([r["id"] for r in items])
        self._wait([r["url"] for r in items], "product")
        failed = db.rows(f"SELECT error FROM jobs WHERE kind='product' AND status='failed' AND created >= ? AND query IN ({','.join('?' * len(items))})", (self.state["started"], *[r["url"] for r in items])) if items else []
        if failed:
            self._note(f"{len(failed)} halaman barang tidak terbaca, jadi ukurannya hanya dilihat dari judul. {failed[0]['error']}")

    def _see(self, picks: dict[str, dict[str, Any]]) -> bool:
        """Nilai foto satu per satu. False kalau modelnya bermasalah, supaya tidak dicoba terus."""
        for n, (cid, r) in enumerate(picks.items()):
            if self.halt.is_set():
                return True
            self._keep(done=n, text=f"Membandingkan foto {registry.get(cid)['short']} dengan gambar")
            if r["size"] and r["size"]["state"] == "diff":
                continue
            try:
                photo.look(cid, r["id"])
            except photo.PhotoError as e:
                self._note(f"Foto {registry.get(cid)['short']} tidak bisa diperiksa. {e}")
            except llm.LLMError as e:
                self._note(f"Pemeriksaan foto berhenti: {e}.")
                return False
        return True


# ------------------------------------------------------------------ dipanggil dari API
def start(pid: str, *, force: bool = False) -> dict[str, Any]:
    p = project.load(pid)
    if not project.lines(p):
        raise ProjectError("Komponennya belum dipilih, jadi belum ada yang bisa dicari")
    if not apify.keys() and not jobs.connected():
        raise ProjectError("Belum ada yang bisa membaca toko. Isi key Apify di Pengaturan, atau pasang ekstensi Chrome di halaman Toko.")
    with _lock:
        if pid in _live:
            raise ProjectError("Pencarian untuk proyek ini sedang berjalan")
        h = _live[pid] = Hunt(pid, force)
    h.start()
    return h.state


def stop(pid: str) -> None:
    h = _live.get(pid)
    if h:
        h.halt.set()
        jobs.cancel_all()


def wait(pid: str, timeout: float = 300) -> dict[str, Any]:
    """Untuk pengujian: tunggu putaran selesai."""
    h = _live.get(pid)
    if h:
        h.join(timeout)
    return status(pid) or {}


def status(pid: str) -> dict[str, Any] | None:
    s = db.get_meta(f"hunt:{pid}")
    if s and s["state"] == "running" and pid not in _live:    # server dimatikan di tengah jalan
        s = {**s, "state": "stopped"}
    return s


def report(pid: str) -> dict[str, dict[str, Any] | None]:
    """Kecocokan tiap barang terpilih dengan gambar."""
    return {cid: x["fit"] for cid, x in project.picks(project.load(pid)).items()}
