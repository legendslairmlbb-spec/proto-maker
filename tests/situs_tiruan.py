"""Situs sungguhan dengan Apify, isi toko, foto produk, dan model vision tiruan.

Dipakai uji di Chrome (test_ui.py) dan untuk melihat tampilannya tanpa internet:

    PROTOMAKER_DATA=/tmp/coba PROTOMAKER_PORT=8799 python tests/situs_tiruan.py

Isi toko tiruannya memakai judul dan harga dari hasil baca Tokopedia yang
disertakan, dengan beberapa keadaan yang disengaja (lihat CASES).
"""

from __future__ import annotations

import io
import json
import sys
import time
from pathlib import Path
from typing import Any

sys.path[:0] = [str(Path(__file__).resolve().parent), str(Path(__file__).resolve().parents[1])]

from PIL import Image  # noqa: E402
from stub_apify import Fake, serve  # noqa: E402
from stub_llm import serve as serve_llm  # noqa: E402

from protomaker import __main__ as program  # noqa: E402
from protomaker import config, db  # noqa: E402
from protomaker.market import apify, photo, shops, store  # noqa: E402
from protomaker.registry import measures, registry  # noqa: E402

KEYS: dict[str, dict[str, Any]] = {
    "apify_api_habis000000000000AAAA1111": {"left": 0, "name": "toko-uji-1", "renew": "2027-01-01T00:00:00.000Z"},
    "apify_api_sedia000000000000BBBB2222": {"left": 3.2, "name": "toko-uji-2"},
    "apify_api_sedia000000000000CCCC3333": {"left": 5.0, "name": "toko-uji-3"},
}
PHOTO = "https://down-id.img.susercontent.com/file/"             # ekor alamatnya nama komponen, supaya uji tahu foto mana yang harus tampil
# Komponen yang sengaja dibuat tidak lancar.
CASES: dict[str, dict[str, Any]] = {
    "boost-mt3608": {"first": "Ukuran modul: 43 x 21 x 14 mm"},                                # pilihan pertama ukurannya beda
    "switch-kcd1": {"odd": "Kepalanya bulat, bukan persegi panjang"},                          # pilihan pertama bentuknya beda di foto
    **{f"holder-18650-{n}": {"text": "Holder baterai 18650, kabel 15 cm. Barang siap kirim."} for n in ("1", "2p", "4p")},      # penjual tidak menulis ukuran
    "jack-dc-022k": {"shop": "tokopedia"}, "gland-pg7": {"shop": "lazada"}, "diode-1n5819": {"shop": None},
}


def _rows(cid: str, shop: str) -> list[dict[str, Any]]:
    case = CASES.get(cid, {})
    if case.get("shop", "shopee") != shop:
        return []
    c = registry.get(cid)
    right = "Ukuran " + ", ".join(f"{ {'hole': 'diameter ulir'}.get(m['key'], m['label'].lower()) } {m['mm']:g} mm" for m in measures(c)) if measures(c) else ""
    base = _titles.get(cid) or [(c["name"], c["price"]["idr"] or 1000)]
    out = []
    for i, (title, price) in enumerate(base[:4]):
        n = 1000 + 10 * list(_words.values()).index(cid) + i
        seller = 1 + n * 7 % 5                                  # lima penjual, supaya barang bisa digabung dalam satu paket
        look = f"{PHOTO}{cid}~{n}"
        url = {"shopee": f"https://shopee.co.id/barang-i.{seller}.{n}", "tokopedia": f"https://www.tokopedia.com/toko-{seller}/barang-{n}", "lazada": f"https://www.lazada.co.id/products/pdp-i{n}.html"}[shop]
        out.append({"name": title + (" SERI-X" if case.get("odd") and i == 0 else ""), "price": price - (3 - i) * 50, "url": url, "shop_id": seller, "item_id": n, "shopName": f"Toko Uji {seller}", "location": "Kota Bandung", "sold_count": 900 - i, "rating": 4.9, "currency": "IDR", "stock": 25,
                    "image_url": look, "images": [look, f"{look}b"], "description": case.get("first") if case.get("first") and i == 0 else case.get("text", right)})
    return out


def _search(shop: str):
    def go(i: dict[str, Any]) -> list[dict[str, Any]]:
        time.sleep(0.5)
        return [{**{k: v for k, v in r.items() if k not in ("stock", "description", "images")}, "search_keyword": q} for q in (i.get("keywords") or i.get("queries") or [i.get("keyword")]) if q in _words for r in _keep(_rows(_words[q], shop))]
    return go


_items: dict[str, dict[str, Any]] = {}
_words: dict[str, str] = {}
_titles: dict[str, list[tuple[str, int]]] = {}


def _keep(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    _items.update({r["url"]: r for r in rows})
    return rows


def _detail(i: dict[str, Any]) -> list[dict[str, Any]]:
    time.sleep(0.15)
    return [{**_items[u], "title": _items[u]["name"]} for u in (i.get("productUrls") or i.get("startUrls") or [i.get("url")]) if u in _items]


def _eye(_system: str, user: str, images: int) -> str:
    if "ONE JSON" not in _system or "same" not in _system:
        return "Kipas"
    cid = next((c["id"] for c in registry.all() if f"{c['name']}." in user), "")
    if "SERI-X" in user:
        return json.dumps({"same": "no", "confidence": 0.93, "seen": "Saklar bulat dengan bingkai bundar.", "differences": [CASES[cid]["odd"]], "sizes": []})
    if cid == "fan-80x25-5v":
        return json.dumps({"same": "unsure", "confidence": 0.4, "seen": "Foto hanya memperlihatkan kemasan.", "differences": [], "sizes": []})
    return json.dumps({"same": "yes", "confidence": 0.9, "seen": "Garis luar, konektor, dan lubangnya sesuai kartu.", "differences": [], "sizes": []})


def picture(cid: str) -> bytes:
    """Foto produk tiruan: gambar komponennya sendiri di atas latar putih."""
    im = Image.open(config.ROOT / "registry" / "gambar" / f"{cid}.png").convert("RGBA")
    page = Image.new("RGBA", im.size, "white")
    page.alpha_composite(im)
    out = io.BytesIO()
    page.convert("RGB").save(out, "JPEG", quality=88)
    return out.getvalue()


def main() -> int:
    db.connect()
    store.seed_if_empty()
    for c in registry.all():
        if c["keywords"] and c["class"] != "material":
            _words[c["keywords"][0]] = c["id"]
            _titles[c["id"]] = [(r["title"], r["price"]) for r in store.candidates(c["id"]) if r["match_status"] == "accept" and not r["flags"] and not r["needs_variant"]]
    table: dict[str, Any] = {s["actor"]: (lambda _i: []) for v in shops.SHOPS.values() for s in [*v["search"], *v["detail"]]}
    table["axery/shopee-scraper"], table["xtracto/shopee-product-detail"] = _search("shopee"), _detail
    for actor, shop in (("fatihtahta/tokopedia-scraper", "tokopedia"), ("shelfscan/tokopedia-scraper", "tokopedia"), ("fatihtahta/lazada-scraper", "lazada")):
        table[actor] = lambda i, find=_search(shop): find(i) if i.get("queries") else _detail(i)
    _, apify.BASE = serve(Fake(KEYS, table))
    _, eye = serve_llm(_eye, [])
    photo.fetch = lambda _market, url: picture(url.rsplit("/", 1)[-1].split("~")[0])
    (config.DATA_DIR / "tiruan.json").write_text(json.dumps({"vision": f"{eye}/v1", "keys": list(KEYS)}), encoding="utf-8")
    sys.argv.append("--diam")
    return program.main()


if __name__ == "__main__":
    raise SystemExit(main())
