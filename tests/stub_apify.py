"""Server Apify tiruan. Alamat, bentuk jawaban, dan nama galatnya mengikuti dokumentasi API v2 Apify."""

from __future__ import annotations

import http.server
import json
import threading
from contextlib import contextmanager
from typing import Any, Callable
from urllib.parse import parse_qs, urlsplit

from protomaker import config, db
from protomaker.market import apify

GOOD = {"left": 5.0}


class Fake:
    """`keys`: {key: {left, error, plan}}. `actors`: {nama: fungsi(input) -> baris | (status, tipe) | {"status": ..., "rows": ...}}."""

    def __init__(self, keys: dict[str, dict], actors: dict[str, Callable[[dict], Any]]) -> None:
        self.keys, self.actors = keys, actors
        self.calls: list[dict[str, Any]] = []
        self.runs: dict[str, dict[str, Any]] = {}
        self.polls = 0                                          # berapa kali status dijawab RUNNING sebelum selesai

    def used(self) -> list[str]:
        """Key yang dipakai untuk setiap permintaan menjalankan scraper, berurutan."""
        return [c["key"] for c in self.calls if c["method"] == "POST" and c["path"].endswith("/runs")]

    def inputs(self, actor: str) -> list[dict]:
        return [c["body"] for c in self.calls if c["method"] == "POST" and c["path"] == f"/v2/actors/{actor.replace('/', '~')}/runs"]

    # ------------------------------------------------------------ jawaban
    def answer(self, method: str, path: str, query: dict, key: str, body: Any) -> tuple[int, Any]:
        fail = lambda code, kind, text="tiruan": (code, {"error": {"type": kind, "message": text}})      # noqa: E731
        k = self.keys.get(key)
        if not key:
            return fail(401, "token-not-provided")
        if k is None or k.get("bad"):
            return fail(401, "user-or-token-not-found")
        if path == "/v2/users/me":
            return 200, {"data": {"id": "u", "username": k.get("name", "akun"), "email": "rahasia@contoh.id", "plan": {"id": k.get("plan", "FREE")}}}
        if path == "/v2/users/me/limits":
            top = k.get("limit", 5.0)
            return 200, {"data": {"monthlyUsageCycle": {"startAt": "2026-12-01T00:00:00.000Z", "endAt": k.get("renew", "2099-01-01T00:00:00.000Z")}, "limits": {"maxMonthlyUsageUsd": top}, "current": {"monthlyUsageUsd": top - k.get("left", 5.0)}}}
        if method == "POST" and path.startswith("/v2/actors/") and path.endswith("/runs"):
            if k.get("error"):
                code, kind = k["error"]
                times = k.get("times")
                if times is None or times > 0:
                    if times is not None:
                        k["times"] = times - 1
                    return fail(code, kind)
            if k.get("left", 5.0) <= 0:
                return fail(402, "not-enough-usage-to-run-paid-actor")
            actor = path.split("/")[3].replace("~", "/")
            if actor not in self.actors:
                return fail(404, "record-not-found")
            out = self.actors[actor](body)
            if isinstance(out, tuple):
                return fail(*out)
            state = out if isinstance(out, dict) else {"rows": out}
            rid = f"run{len(self.runs) + 1}"
            self.runs[rid] = {"status": state.get("status", "SUCCEEDED"), "rows": state.get("rows", []), "text": state.get("text", ""), "left": self.polls, "key": key, "query": query, "aborted": False}
            return 201, {"data": {"id": rid, "status": "READY", "defaultDatasetId": f"set-{rid}"}}
        if path.startswith("/v2/actor-runs/"):
            rid = path.split("/")[3]
            r = self.runs[rid]
            if path.endswith("/abort"):
                r["aborted"], r["status"], r["left"] = True, "ABORTED", 0
            if r["left"] > 0:
                r["left"] -= 1
                return 200, {"data": {"id": rid, "status": "RUNNING", "defaultDatasetId": f"set-{rid}"}}
            return 200, {"data": {"id": rid, "status": r["status"], "statusMessage": r["text"], "defaultDatasetId": f"set-{rid}", "usageTotalUsd": 0.01}}
        if path.startswith("/v2/datasets/"):
            return 200, self.runs[path.split("/")[3].removeprefix("set-")]["rows"]
        return fail(404, "page-not-found")


def serve(fake: Fake) -> tuple[http.server.ThreadingHTTPServer, str]:
    """Nyalakan server tiruannya. Kembalian: server dan alamat dasarnya."""

    class H(http.server.BaseHTTPRequestHandler):
        def _go(self) -> None:
            n = int(self.headers.get("Content-Length") or 0)
            body = json.loads(self.rfile.read(n)) if n else None
            u = urlsplit(self.path)
            key = (self.headers.get("Authorization") or "").removeprefix("Bearer ")
            fake.calls.append({"method": self.command, "path": u.path, "query": parse_qs(u.query), "key": key, "body": body, "url": self.path})
            code, data = fake.answer(self.command, u.path, parse_qs(u.query), key, body)
            raw = json.dumps(data).encode()
            self.send_response(code)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)

        do_GET = do_POST = _go                                  # noqa: N815

        def log_message(self, *_a) -> None:
            pass

    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv, f"http://127.0.0.1:{srv.server_address[1]}/v2"


@contextmanager
def stub(keys: dict[str, dict], actors: dict[str, Callable[[dict], Any]], **market: Any):
    fake = Fake(keys, actors)
    srv, base = serve(fake)
    old, apify.BASE = apify.BASE, base
    config.save_settings({"apify": {"keys": ",".join(keys), **market}})
    db.set_meta("apify", {})
    try:
        yield fake
    finally:
        apify.BASE = old
        config.save_settings({"apify": dict(config.DEFAULTS["apify"])})
        db.set_meta("apify", {})
        srv.shutdown()
