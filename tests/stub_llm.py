"""Server LLM tiruan dengan dua protokol (OpenAI dan Anthropic). Jawabannya ditentukan oleh uji."""

from __future__ import annotations

import http.server
import json
import threading
from contextlib import contextmanager
from typing import Any, Callable

from protomaker import config


def serve(reply: Callable[[str, str, int], Any], seen: list[dict[str, Any]]) -> tuple[http.server.ThreadingHTTPServer, str]:
    """`reply(system, user, jumlah_gambar)` mengembalikan teks, atau angka status HTTP untuk meniru galat."""

    class H(http.server.BaseHTTPRequestHandler):
        def do_POST(self) -> None:                             # noqa: N802
            body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            if self.path.endswith("/chat/completions"):
                system, user = body["messages"][0]["content"], body["messages"][1]["content"]
                images = 0 if isinstance(user, str) else sum(x["type"] == "image_url" for x in user)
                user = user if isinstance(user, str) else next(x["text"] for x in user if x["type"] == "text")
            else:
                system, parts = body["system"], body["messages"][0]["content"]
                images, user = sum(x["type"] == "image" for x in parts), next(x["text"] for x in parts if x["type"] == "text")
            seen.append({"path": self.path, "system": system, "user": user, "images": images, "auth": self.headers.get("Authorization") or self.headers.get("x-api-key"), "body": body})
            out = reply(system, user, images)
            code = out if isinstance(out, int) else 200
            data = {"error": {"message": "tiruan"}} if code != 200 else {"choices": [{"message": {"content": out}}]} if self.path.endswith("/chat/completions") else {"content": [{"type": "text", "text": out}]}
            raw = json.dumps(data).encode()
            self.send_response(code)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)

        def log_message(self, *_a) -> None:
            pass

    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv, f"http://127.0.0.1:{srv.server_address[1]}"


@contextmanager
def stub(reply: Callable[[str, str, int], Any], provider: str = "openai", vision: bool = False):
    seen: list[dict[str, Any]] = []
    srv, base = serve(reply, seen)
    base += "/v1" if provider == "openai" else ""
    config.save_settings({"llm": {"provider": provider, "base_url": base, "model": "tiruan", "api_key": "rahasia", "vision": vision}})
    try:
        yield seen
    finally:
        config.save_settings({"llm": {"provider": "none", "base_url": "", "model": "", "api_key": "", "vision": True}})
        srv.shutdown()
