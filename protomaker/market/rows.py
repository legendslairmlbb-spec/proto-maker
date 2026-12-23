"""Membaca baris hasil scraper Apify menjadi data listing yang seragam.

Tiap scraper memakai nama kolom sendiri dan bisa berubah kapan saja, jadi setiap
kolom dicari di beberapa tempat. Kolom yang tidak dikenali dibiarkan kosong,
bukan ditebak.
"""

from __future__ import annotations

import html
import re
from typing import Any, Iterable

from . import shops

TITLE = ("product_core.product_title", "title", "name", "productName", "entity.title")
URL = ("url", "link", "productUrl", "product_url", "entity.url")
PRICE = ("price.salePrice", "price.offered", "price.minPrice", "price", "pricing_and_inventory.current_price", "pricing.price", "pricing.sale_price", "sale_price_value", "price_min", "priceText")
BEFORE = ("original_price", "originalPrice", "price_before_discount", "price.listPrice", "price.listed", "pricing.original_price", "pricing_and_inventory.original_price_display", "originalPriceText")
STOCK = ("stock", "pricing_and_inventory.stock_value")
RATING = ("rating_star", "performance_and_flags.rating", "metrics.rating", "review.absoluteRating", "review.decimalRating", "rating", "review.rating", "ratingScore")
SOLD = ("sold_count", "soldCount", "performance_and_flags.sold_count", "metrics.sales_count", "soldCountTotal", "statistics.sold", "orders_count", "sold", "historical_sold", "soldText")
SHOP = ("shopName", "shop_name", "shop.name", "seller_and_platform_context.shop_name", "seller.seller_name", "merchantName", "merchant.name", "store_name", "sellerName", "shop")
CITY = ("shopCity", "seller_and_platform_context.shop_city", "seller.seller_location", "shop_location", "location", "shopLocation", "shop.location", "merchant.location")
PHOTOS = ("images", "media_assets.primary_image_url", "media_assets.gallery", "media.primary_image_url", "media.image_urls", "image_url", "imageUrl", "image")
SPECS = ("attributes", "specifications", "specs", "product.specifications")
SEED = ("search_keyword", "_search_term", "source_context.search_query", "search_listing_context.search_query", "source_context.seed_value", "searchQuery", "searchTerm", "query", "keyword")
GONE = re.compile(r"out[\s_-]*of[\s_-]*stock|sold[\s_-]*out|habis|^empty$", re.I)


def _dig(row: Any, path: str) -> Any:
    for part in path.split("."):
        if not isinstance(row, dict):
            return None
        row = row.get(part)
    return row


def _found(row: dict, paths: Iterable[str]) -> Iterable[Any]:
    return (v for v in (_dig(row, p) for p in paths) if v not in (None, "", [], {}))


def _text(row: dict, paths: Iterable[str]) -> str | None:
    return next((" ".join(v.split()) for v in _found(row, paths) if isinstance(v, str) and v.strip()), None)


def number(v: Any) -> float | None:
    """1500, "Rp2.529.400", "1,2RB+", "0,4", "50+ terjual"."""
    if isinstance(v, bool):
        return None
    if isinstance(v, (int, float)):
        return float(v)
    if not isinstance(v, str):
        return None
    m = re.search(r"(\d[\d.,]*)\s*(rb|jt|k)?", v.lower())
    if not m:
        return None
    digits, unit = m.group(1).strip(".,"), m.group(2)
    if not unit and re.fullmatch(r"\d{1,3}(?:[.,]\d{3})+", digits):
        digits = re.sub(r"[.,]", "", digits)
    try:
        return float(digits.replace(",", ".")) * {"rb": 1e3, "k": 1e3, "jt": 1e6}.get(unit or "", 1)
    except ValueError:
        return None


def _number(row: dict, paths: Iterable[str], low: float = 0, high: float = 1e13) -> float | None:
    return next((n for n in map(number, _found(row, paths)) if n is not None and low < n <= high), None)


def plain(text: str) -> str:
    """Teks biasa dari deskripsi yang mungkin berisi HTML."""
    text = re.sub(r"(?i)<br\s*/?>|</(?:p|li|div|tr|h\d)>", "\n", text)
    text = html.unescape(re.sub(r"<[^>]*>", " ", text)).replace("\xa0", " ")
    return "\n".join(line for line in (" ".join(x.split()) for x in text.splitlines()) if line)


def _specs(row: dict) -> list[str]:
    out: list[str] = []
    for v in _found(row, SPECS):
        pairs = v.items() if isinstance(v, dict) else [(x.get("name") or x.get("title") or x.get("label"), x.get("value")) for x in v if isinstance(x, dict)] if isinstance(v, list) else []
        out += [f"{k}: {x}" for k, x in pairs if isinstance(k, str) and isinstance(x, (str, int, float)) and not isinstance(x, bool)]
    return out[:40]


def _photos(row: dict) -> list[str]:
    out: list[str] = []
    for v in _found(row, PHOTOS):
        for x in v if isinstance(v, list) else [v]:
            if isinstance(x, dict):
                x = next((x[k] for k in ("full", "image_url_original", "original", "url", "thumbnail") if isinstance(x.get(k), str)), None)
            if isinstance(x, str) and x.startswith("//"):
                x = "https:" + x
            if isinstance(x, str) and x.startswith("https://") and x not in out:
                out.append(x)
    return out[:8]


def _variants(row: dict) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for v in _found(row, ("models", "product.variants", "variants", "options")):
        for x in v if isinstance(v, list) else []:
            if isinstance(x, str):
                x = {"name": x}
            if not isinstance(x, dict):
                continue
            name = next((x[k] for k in ("name", "title", "variantName", "label", "value") if isinstance(x.get(k), str)), None)
            if not name and isinstance(x.get("options"), list):
                name = ", ".join(str(o.get("value_name") or o.get("value") or o.get("name") or "") if isinstance(o, dict) else str(o) for o in x["options"]).strip(", ")
            if not name:
                continue
            flags = [x.get("has_stock"), x.get("inStock"), x.get("in_stock"), x.get("available"), x.get("isAvailable"), _dig(x, "availability.in_stock")]
            left = number(x.get("stock"))
            out.append({"name": name, "selected": bool(x.get("selected") or x.get("is_selected")), "available": not (False in flags or left == 0)})
        if out:
            break
    return out


def _stock(row: dict) -> int | None:
    n = next((number(v) for v in _found(row, STOCK) if number(v) is not None), None)
    state = [str(v) for v in _found(row, ("availability", "status", "stockStatus", "availability.stock_status")) if isinstance(v, str)]
    if any(GONE.search(s) for s in state) or False in (row.get("inStock"), _dig(row, "availability.in_stock"), row.get("buyable")):
        return 0
    if n is None or n < 0 or row.get("is_hide_stock"):
        return None
    return int(n)


def _rupiah(market: str, v: float | None) -> int | None:
    if v is None:
        return None
    if market == "shopee" and v >= 1e8 and v % 1e5 == 0:      # satuan mentah Shopee: seperseratus ribu rupiah
        v /= 1e5
    return round(v)


def read(market: str, row: dict[str, Any]) -> dict[str, Any] | None:
    """Satu baris scraper menjadi data listing, atau None kalau bukan produk."""
    title, url = _text(row, TITLE), _text(row, URL)
    if market == "shopee" and not url and row.get("shop_id") and row.get("item_id"):
        url = f"https://shopee.co.id/product/{row['shop_id']}/{row['item_id']}"
    if not title or not url or not (url := shops.tidy(market, url)):
        return None
    money = _text(row, ("currency", "pricing.currency"))
    rupiah = not money or money.strip(". ").upper() in ("IDR", "RP")
    price = _rupiah(market, _number(row, PRICE)) if rupiah else None
    before = _rupiah(market, _number(row, BEFORE)) if rupiah else None
    city = _text(row, CITY)
    kg = (_text(row, ("weightUnit", "product_core.product_weight_unit")) or "").upper().startswith("K")
    weight = _number(row, ("weight", "product_core.product_weight"))
    text = next((plain(v) for v in _found(row, ("description", "product.description")) if isinstance(v, str)), "")
    photos = _photos(row)
    return {
        "marketplace": market, "url": url, "title": title, "price": price, "price_before": before if price and before and before > price else None,
        "stock": _stock(row), "rating": _number(row, RATING, 0, 5), "sold": _number(row, SOLD, -1), "shop": _text(row, SHOP), "city": city.title() if city and city.isupper() else city,
        "badge": "Mall" if row.get("is_mall") is True or _dig(row, "shop.is_official_shop") is True else None, "image": photos[0] if photos else None, "images": photos,
        "preorder": any(v is True for v in _found(row, ("is_pre_order", "preorder", "preOrder", "isPreOrder"))), "min_order": _number(row, ("minOrder", "min_order", "availability.min_quantity")),
        "weight_g": round(weight * (1000 if kg else 1)) if weight else None, "variants": _variants(row), "description": "\n".join([*_specs(row), text]).strip() or None,
    }


def seed(row: dict[str, Any]) -> str | None:
    """Kata kunci yang menghasilkan baris ini, untuk membagi hasil pencarian gabungan."""
    return _text(row, SEED)
