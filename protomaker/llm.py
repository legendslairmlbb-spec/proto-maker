"""Penghubung LLM opsional.

Dua protokol didukung:
- `openai`     : semua server yang kompatibel /chat/completions (Ollama, 9router, OpenRouter, Gemini, OpenAI, LM Studio)
- `anthropic`  : Claude Messages API

Permintaan yang membawa gambar dikirim lewat vision adapter: model terpisah di
pengaturan `vision`, atau LLM utama kalau model itu bisa melihat gambar.

Semua fitur inti tetap berjalan ketika provider diatur ke `none`.
"""

from __future__ import annotations

import base64
import json
import re
from typing import Any

import httpx

from . import config

DEFAULT_URL = {"openai": "http://localhost:11434/v1", "anthropic": "https://api.anthropic.com"}


class LLMError(RuntimeError):
    pass


def _cfg(images: bool = False) -> dict[str, Any] | None:
    """Pengaturan model untuk satu permintaan, atau None kalau belum ada yang bisa dipakai."""
    s = config.settings()
    own = images and s["vision"]["provider"] != "llm"
    c = s["vision"] if own else s["llm"]
    ok = c["provider"] in DEFAULT_URL and c["model"] and (own or not images or c.get("vision"))
    return c if ok else None


def enabled() -> bool:
    return _cfg() is not None


def vision_enabled() -> bool:
    return _cfg(images=True) is not None


def vision_model() -> str:
    return (_cfg(images=True) or {}).get("model", "")


def _mime(b: bytes) -> str:
    return "image/jpeg" if b[:2] == b"\xff\xd8" else "image/webp" if b[8:12] == b"WEBP" else "image/png"


def ask(system: str, user: str, images: list[bytes] | None = None, *, max_tokens: int = 4000, timeout: float = 120) -> str:
    c = _cfg(images=bool(images))
    if c is None:
        raise LLMError("Model yang bisa melihat gambar belum diatur" if images else "LLM belum diatur")
    base = (c["base_url"] or DEFAULT_URL[c["provider"]]).rstrip("/")
    try:
        if c["provider"] == "anthropic":
            content: list[dict] = [
                {"type": "image", "source": {"type": "base64", "media_type": _mime(b), "data": base64.b64encode(b).decode()}} for b in images or []
            ]
            content.append({"type": "text", "text": user})
            r = httpx.post(
                f"{base}/v1/messages", timeout=timeout,
                headers={"x-api-key": c["api_key"], "anthropic-version": "2023-06-01"},
                json={"model": c["model"], "max_tokens": max_tokens, "system": system, "messages": [{"role": "user", "content": content}]},
            )
            r.raise_for_status()
            return "".join(b.get("text", "") for b in r.json().get("content", []) if b.get("type") == "text")
        parts: Any = user
        if images:
            parts = [{"type": "text", "text": user}] + [
                {"type": "image_url", "image_url": {"url": f"data:{_mime(b)};base64," + base64.b64encode(b).decode()}} for b in images
            ]
        payload = {"model": c["model"], "messages": [{"role": "system", "content": system}, {"role": "user", "content": parts}]}
        for extra in ({"max_tokens": max_tokens, "temperature": 0.2}, {"max_completion_tokens": max_tokens}):      # model baru menolak dua parameter pertama
            r = httpx.post(f"{base}/chat/completions", timeout=timeout, headers={"Authorization": f"Bearer {c['api_key'] or 'none'}"}, json={**payload, **extra})
            if r.status_code != 400:
                break
        r.raise_for_status()
        return r.json()["choices"][0]["message"]["content"] or ""
    except httpx.HTTPStatusError as e:
        code = e.response.status_code
        hint = {401: "kunci API ditolak", 403: "akses ditolak", 404: "alamat atau nama model salah", 429: "batas pemakaian tercapai"}.get(code, "server menolak")
        raise LLMError(f"{hint} (HTTP {code})") from None
    except httpx.TimeoutException:
        raise LLMError("server terlalu lama menjawab") from None
    except httpx.HTTPError:
        raise LLMError(f"tidak bisa menghubungi {base}") from None
    except (KeyError, IndexError, ValueError):
        raise LLMError("format jawaban server tidak dikenali") from None


def ask_json(system: str, user: str, images: list[bytes] | None = None, **kw: Any) -> dict[str, Any]:
    text = ask(system, user, images, **kw)
    return extract_json(text)


def extract_json(text: str) -> dict[str, Any]:
    fenced = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", text, re.S)
    raw = fenced.group(1) if fenced else text[text.find("{"): text.rfind("}") + 1]
    try:
        out = json.loads(raw)
    except json.JSONDecodeError:
        raise LLMError("jawaban LLM bukan JSON yang sah") from None
    if not isinstance(out, dict):
        raise LLMError("jawaban LLM bukan objek JSON")
    return out


def extract_code(text: str) -> str:
    m = re.search(r"```(?:python)?\s*\n(.*?)```", text, re.S)
    return (m.group(1) if m else text).strip() + "\n"


def test(images: list[bytes] | None = None) -> dict[str, Any]:
    if images:
        answer = ask("Jawab dengan satu kalimat pendek berbahasa Indonesia.", "Benda apa yang terlihat di gambar ini?", images, max_tokens=300, timeout=90)
    else:
        answer = ask("Jawab dengan satu kata.", "Tulis kata: siap", max_tokens=200, timeout=40)
    return {"ok": True, "answer": " ".join(answer.split())[:200]}
