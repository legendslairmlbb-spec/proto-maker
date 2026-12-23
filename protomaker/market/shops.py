"""Toko yang bisa dicari, urutannya, dan scraper Apify untuk masing-masing.

Isinya ada di `registry/toko.json`. Kalau sebuah scraper mati atau ada yang lebih
murah, cukup ganti di berkas itu; kode tidak perlu diubah.
"""

from __future__ import annotations

import json
import re
from typing import Any
from urllib.parse import urlsplit

from .. import config

SHOPS: dict[str, dict[str, Any]] = json.loads((config.ROOT / "registry" / "toko.json").read_text(encoding="utf-8"))
NAMES = {k: v["name"] for k, v in SHOPS.items()}
CHROME = tuple(k for k, v in SHOPS.items() if v.get("chrome"))         # bisa juga dibaca ekstensi Chrome
HOME = {"shopee": "https://shopee.co.id", "tokopedia": "https://www.tokopedia.com", "lazada": "https://www.lazada.co.id", "blibli": "https://www.blibli.com", "aliexpress": "https://www.aliexpress.com"}


def order() -> list[str]:
    """Urutan pencarian: Shopee, Tokopedia, lalu toko lain yang dinyalakan pengguna."""
    others = config.settings()["apify"]["others"]
    return [k for k, v in SHOPS.items() if v.get("first")] + [k for k, v in SHOPS.items() if not v.get("first") and k in others]


def rank(market: str) -> int:
    return list(SHOPS).index(market)


def tidy(market: str, url: str) -> str | None:
    """Alamat produk tanpa pelacak. None kalau bukan milik toko itu."""
    url = (url or "").strip()
    if url.startswith("//"):
        url = "https:" + url
    elif url.startswith("/"):
        url = HOME[market] + url
    try:
        u = urlsplit(url)
        host = (u.hostname or "").lower()
    except ValueError:
        return None
    if u.scheme != "https" or not any(host == h or host.endswith("." + h) for h in SHOPS[market]["hosts"]) or len(u.path) < 2:
        return None
    return HOME[market] + u.path.rstrip("/")


def shopee_ids(url: str) -> tuple[str, str] | None:
    """Nomor toko dan nomor barang; dua bentuk alamat Shopee menunjuk barang yang sama."""
    m = re.search(r"-i\.(\d+)\.(\d+)$", url) or re.search(r"/product/(\d+)/(\d+)$", url)
    return (m.group(1), m.group(2)) if m else None


def seller(listing: dict[str, Any]) -> str | None:
    """Pengenal toko penjual dari alamat barangnya: segmen pertama di Tokopedia, nomor toko di Shopee."""
    if listing["marketplace"] == "tokopedia":
        return urlsplit(listing["url"]).path.strip("/").split("/")[0] or None
    ids = shopee_ids(listing["url"]) if listing["marketplace"] == "shopee" else None
    return ids[0] if ids else None


def fill(scraper: dict[str, Any], *, queries: list[str] | None = None, urls: list[str] | None = None, limit: int = 1) -> dict[str, Any]:
    """Isi templat masukan scraper."""
    top = max(limit, scraper.get("min", 1))
    values = {"$queries": queries, "$query": (queries or [None])[0], "$urls": urls, "$url": (urls or [None])[0], "$max": top, "$count": len(urls or [])}
    return {k: values[v] if isinstance(v, str) and v in values else v for k, v in scraper["input"].items()}


def photo_ok(market: str, host: str) -> bool:
    """Alamat foto hanya boleh dari server gambar milik toko itu."""
    host = host.lower()
    return any(host == h or host.endswith("." + h) for h in SHOPS[market]["images"])


def cost(market: str, limit: int) -> dict[str, float]:
    """Perkiraan biaya dalam USD untuk mencari satu barang dan membuka satu halaman barang, di luar biaya platform."""
    s, d = SHOPS[market]["search"][0], (SHOPS[market]["detail"] or [{"usd": 0}])[0]
    return {"search": round(s["usd"] * max(limit, s.get("min", 1)) + s.get("start_usd", 0) / (8 if s.get("many") else 1), 4), "detail": d["usd"]}
