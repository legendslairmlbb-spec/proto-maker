"""Ukuran yang ditulis penjual, dibandingkan dengan ukuran di gambar teknik.

Hasilnya hanya menilai barang: cocok, selisih sedikit, atau beda. Angka penjual
tidak pernah mengubah gambar tanpa persetujuan pengguna, karena yang ditulis
sering kali ukuran kemasan, ukuran lubang, atau ukuran varian lain.
"""

from __future__ import annotations

import re
from itertools import permutations
from typing import Any, Iterable

from ..registry import measures
from .features import extract

NUM = r"(\d{1,4}(?:\.\d{1,2})?)"
UNIT = r"(mm|cm|inch)?"
BOX = re.compile(rf"(?<![\w.]){NUM}\s*{UNIT}\s*x\s*{NUM}\s*{UNIT}(?:\s*x\s*{NUM}\s*{UNIT})?(?![\d.]*\d)(?!\s*(?:x|w|v|a|ma|mah|wp|watt|volt|pcs|pc|buah|pin|slot|ohm|led|meter)\b)")
WORDS = {
    "w": r"panjang|length|sisi", "h": r"lebar|width", "d": r"tinggi|height|tebal|ketebalan|thickness", "dia": r"diameter|dia|ø", "hole": r"ulir|drat|thread|lubang|lobang|hole",
}
ONE = re.compile(rf"\b({'|'.join(WORDS.values())})\b([^\d\n]{{0,28}}?)(?<![\w.]){NUM}\s*(mm|cm)\b")
SKIP = {
    "pack": r"paket|kemasan|packing|packaging|box|dus|kardus|karton|pengiriman|volume", "bolt": r"baut|sekrup|mounting|bor\b|jarak", "screen": r"layar|display area|area aktif|visible|viewing|active|tampil\w*|resolusi|pixel|piksel",
    "cable": r"kabel|cable|selang|tali|angkat|lift|head\b", "pin": r"\bas\b|poros|shaft|colokan|plug|jack in|pitch",
}
OWN = r"ukuran|dimensi|dimension|size|pcb|modul\w*|board|papan|body|bodi|badan|rangka|frame|bezel|p x l"
PLUG = {5.5, 2.1, 2.5}                                         # ukuran colokan DC, bukan ulir soketnya
PIXELS = {(128, 64), (128, 32), (16, 2), (20, 4), (84, 48), (160, 128), (240, 240)}
HALF_CM = 5.0
LOW = 1.0                                                      # selebihnya disebut apa adanya, walau barang yang lebih kecil tetap muat
RANK = {"same": 0, "near": 1, "diff": 2}


def _clean(text: str) -> str:
    t = (text or "").lower().replace("×", "x").replace("✕", "x").replace("*", "x").replace("±", " ").replace("+/-", " ")
    t = re.sub(r'(\d)\s*(?:"|”|″|inci\b|inch\b)', r"\1 inch", t)
    t = re.sub(r"(\d),(\d)", r"\1.\2", t)
    t = re.sub(r"\(\s*(?:p|l|t|w|h|d|panjang|lebar|tinggi|tebal|length|width|height)\s*\)", " ", t)          # 36mm(L) x 17mm(W)
    t = re.sub(r"(?<=x)\s*(?:p|l|t|w|h|d)\s*[:=]?\s*(?=\d)|(?<![\w])(?:p|l|w)\s*[:=]?\s*(?=\d[\d.]*\s*(?:mm|cm)?\s*x)", " ", t)
    t = re.sub(r"\b(?:mili|milimeter|millimeter)\b", "mm", t)
    return re.sub(r"[ \t]+", " ", t)


def _segments(text: str) -> Iterable[str]:
    """Potongan kalimat beserta judul kecil di atasnya ("Ukuran paket:" lalu baris angka)."""
    head = ""
    for line in re.split(r"[\n;|•]+|(?<=\D)\.\s|\.\s+(?=\D)|,\s+", text):
        line = line.strip()
        if not line:
            continue
        yield (head + " " + line).strip() if head and not re.search(OWN + "|" + "|".join(SKIP.values()), line) else line
        head = line if line.endswith(":") and len(line) < 40 else ""


def _label(before: str) -> str:
    """Kata terakhir sebelum angka yang menjelaskan angka itu ukuran apa."""
    spots = [(m.end(), name) for name, pat in [*SKIP.items(), ("own", OWN), ("hole", r"lubang|lobang|hole|cutout|cut out")] for m in re.finditer(pat, before)]
    return max(spots)[1] if spots else ""


def _mm(v: str, unit: str | None) -> float:
    return round(float(v) * {"cm": 10, "inch": 25.4}.get(unit or "mm", 1), 2)


def read(text: str, source: str) -> list[dict[str, Any]]:
    """Semua klaim ukuran dalam satu teks. Tiap klaim: {box|axes, label, unit, strong, source, text}."""
    out: list[dict[str, Any]] = []
    for seg in _segments(_clean(text)[:6000]):
        for m in BOX.finditer(seg):
            a, ua, b, ub, c, uc = m.groups()
            label = _label(seg[:m.start()][-60:])
            nums = [float(x) for x in (a, b, c) if x]
            if label in SKIP or tuple(int(n) for n in nums[:2]) in PIXELS or set(nums) <= PLUG:
                continue
            last = uc or ub or ua
            values = [_mm(v, u or last) for v, u in ((a, ua), (b, ub), (c, uc)) if v]
            whole = [(u or last) == "cm" and "." not in v for v, u in ((a, ua), (b, ub), (c, uc)) if v]
            out.append({"box": values, "whole": whole, "label": label, "unit": last, "strong": source != "deskripsi" or label != "", "source": source, "text": _quote(seg, m)})
        axes: dict[str, float] = {}
        whole = set()
        for m in ONE.finditer(BOX.sub(" ", seg)):
            word, between, value, unit = m.groups()
            if any(re.search(p, between) for p in SKIP.values()) or re.search(SKIP["bolt"] + "|" + SKIP["cable"] + "|" + SKIP["pack"], seg[max(0, m.start() - 12):m.start()]) or re.match(r"\s*(?:paket|kabel)", between):
                continue
            key = "hole" if re.search(WORDS["hole"], word + between) else next(k for k, pat in WORDS.items() if re.fullmatch(pat, word))
            axes.setdefault(key, _mm(value, unit))
            if unit == "cm" and "." not in value:
                whole.add(key)
        if axes:
            out.append({"axes": axes, "whole": whole, "label": "own", "unit": "mm", "strong": True, "source": source, "text": seg.strip()[:80]})
    return _join(out)


def _quote(seg: str, m: re.Match) -> str:
    head = seg[max(0, m.start() - 24):m.start()]
    if m.start() > 24 and seg[m.start() - 25].strip():          # jangan mulai di tengah kata
        head = head.partition(" ")[2]
    return " ".join((head + m.group()).split())


def _join(claims: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Panjang, lebar, dan tinggi yang ditulis di baris terpisah disatukan."""
    ones = [c for c in claims if "axes" in c]
    if len(ones) > 1 and sum(len(c["axes"]) for c in ones) == len({k for c in ones for k in c["axes"]}):
        joined = {**ones[0], "axes": {k: v for c in ones for k, v in c["axes"].items()}, "whole": {k for c in ones for k in c.get("whole", ())}, "text": ", ".join(c["text"] for c in ones)[:80]}
        return [c for c in claims if "box" in c] + [joined]
    return claims


def _state(gap: float, t: dict[str, Any]) -> str:
    room = t["over"] if gap > 0 else t["under"]
    if abs(gap) <= room + 1e-6:
        return "same"
    return "near" if t["soft"] or abs(gap) <= room * 2 + 1e-6 else "diff"


def _rate(values: dict[str, float], targets: list[dict[str, Any]], claim: dict[str, Any], whole: set[str]) -> dict[str, Any] | None:
    """Nilai satu susunan angka terhadap ukuran di gambar. `whole`: sisi yang ditulis dalam sentimeter bulat, jadi bisa meleset 5 mm."""
    rows = []
    for t in targets:
        v = values.get(t["key"])
        if v is None:
            continue
        if not t["mm"] / 3 <= v <= t["mm"] * 3:               # mustahil barang yang sama: hampir pasti ukuran kemasan atau bagian lain
            return None
        gap = round(v - t["mm"], 2)
        state = _state(gap, t)
        rough = t["key"] in whole and state != "same" and abs(gap) <= HALF_CM
        rows.append({"key": t["key"], "label": t["label"], "want": t["mm"], "got": v, "gap": gap, "state": "near" if rough else state, "rough": rough, "alt": bool(t.get("alt")), "source": claim["source"], "text": claim["text"]})
    if not rows:
        return None
    worst = max(rows, key=lambda r: RANK[r["state"]])["state"]
    return {"rows": rows, "state": worst, "score": (RANK[worst], -len(rows), sum(abs(r["gap"]) / r["want"] for r in rows))}


def _tries(c: dict, targets: list[dict[str, Any]], claim: dict[str, Any]) -> Iterable[tuple[dict[str, float], list[dict[str, Any]], set[str]]]:
    """Semua cara membaca satu klaim: urutan angka dan satuannya sering tidak ditulis jelas. Hasil: (ukuran, sasaran, sisi yang dibulatkan)."""
    kind, d = c["mount"]["type"], c["dims"]
    if "axes" in claim:
        a, whole = claim["axes"], claim.get("whole", set())
        if kind == "nut":
            v = a.get("hole", a.get("dia"))
            if v is not None and v not in PLUG:
                yield {"hole": v}, targets, set()
            return
        round_ = {"fan": "w", "in_holder": "h"}.get(kind, "w" if c["mount"].get("fix") == "ring" else None)
        base = {k: a[k] for k in ("w", "h", "d") if k in a}
        if round_ and "dia" in a:
            base[round_] = a["dia"]
            whole = whole | ({round_} if "dia" in whole else set())
        yield base, targets, whole
        if "w" in base and "h" in base:
            yield {**base, "w": base["h"], "h": base["w"]}, targets, {{"w": "h", "h": "w"}.get(k, k) for k in whole}
        return
    if kind == "nut":
        return
    scales = (1,) if claim["unit"] else (1, 10)
    sets = [targets]
    if kind == "snap" and claim["label"] in ("hole", "", "own"):
        cut = c["mount"]["cut"]
        # Penjual saklar sering menulis ukuran lubang panelnya, bukan bingkainya.
        sets.append([{**targets[0], "label": "Panjang lubang", "mm": cut["w"], "over": 0.6, "under": 0.6, "alt": True}, {**targets[1], "label": "Lebar lubang", "mm": cut["h"], "over": 0.6, "under": 0.6, "alt": True}])
        if claim["label"] == "hole":
            sets = sets[1:]
    elif claim["label"] == "hole":
        return
    for ts in sets:
        have = {t["key"] for t in ts}
        axes = ("w", "h", "d")
        for scale in scales:
            v = [round(x * scale, 2) for x in claim["box"]]
            flat = [w or (scale == 10 and float(x).is_integer()) for w, x in zip(claim["whole"], claim["box"])]
            for pick in permutations(axes, len(v)):
                got, whole = dict(zip(pick, v)), {k for k, w in zip(pick, flat) if w}
                if kind == "fan" and "h" in got:
                    if abs(got["h"] - got.get("w", got["h"])) > 3:
                        continue
                    got.setdefault("w", got["h"])
                rest = [k for k in got if k not in have and not (kind == "fan" and k == "h")]
                if any(not 0.4 * d[k] <= got[k] <= 2.2 * d[k] for k in rest):          # angka sisa harus masuk akal sebagai sisi yang tidak dipakai casing
                    continue
                if len(v) == 2 and "d" in got and kind in ("board", "holder", "surface", "flange") and {"w", "h"} <= have:
                    continue                                  # dua angka pada papan selalu tapaknya
                yield {k: x for k, x in got.items() if k in have}, ts, whole


def _photo_claims(photo: Any) -> list[dict[str, Any]]:
    axes: dict[str, float] = {}
    for p in photo if isinstance(photo, list) else []:
        if not isinstance(p, dict) or not isinstance(p.get("what"), str) or isinstance(p.get("value"), bool) or not isinstance(p.get("value"), (int, float)):
            continue
        key = next((k for k, pat in WORDS.items() if re.search(rf"\b(?:{pat})\b", p["what"].lower())), None)
        unit = str(p.get("unit") or "mm").lower()
        if key and unit in ("mm", "cm") and 0 < p["value"] < 3000 and not any(re.search(x, p["what"].lower()) for x in SKIP.values()):
            axes.setdefault(key, _mm(str(p["value"]), unit))
    return [{"axes": axes, "label": "own", "unit": "mm", "strong": True, "source": "foto", "text": ", ".join(f"{k} {v:g}" for k, v in axes.items())}] if axes else []


def _fan_claims(title: str) -> list[dict[str, Any]]:
    """Judul kipas sering hanya memuat kode rangka, misalnya 12025."""
    f = extract(title)
    return [{"axes": {k: v}, "label": "own", "unit": "mm", "strong": True, "source": "judul", "text": " ".join(title.split())[:80]} for k, found in (("w", f.sizes), ("d", f.thick)) for v in sorted(found) if v >= 8]


def _bare(title: str) -> list[dict[str, Any]]:
    """"Push button 12mm": satu-satunya ukuran di judul komponen panel adalah ulirnya."""
    t = BOX.sub(" ", _clean(title))
    found = {_mm(v, u) for v, u in re.findall(rf"(?<![\w.]){NUM}\s*(mm|cm)\b", t)} - PLUG
    return [{"axes": {"hole": found.pop()}, "label": "own", "unit": "mm", "strong": True, "source": "judul", "text": " ".join(title.split())[:80]}] if len(found) == 1 else []


def judge(component: dict, *, title: str = "", description: str = "", variant: str | None = None, photo: Any = None) -> dict[str, Any]:
    """Hasil: {state, rows, note}. state: same | near | diff | part | missing | type."""
    targets = measures(component)
    if not targets:
        return {"state": "type", "rows": [], "note": ""}
    kind = component["mount"]["type"]
    first = read(variant, "varian") if variant else []
    claims = [*read(title, "judul"), *read(description, "deskripsi"), *_photo_claims(photo)]
    if kind == "fan":
        claims += _fan_claims(title)
    elif kind == "nut":
        claims += _bare(title)
    best = _best(component, targets, first)
    rows = {r["key"]: r for r in best["rows"]} if best else {}
    for r in _merge(component, targets, claims):
        rows.setdefault(r["key"], r)
    if not rows:
        baku = component["dims_source"] == "standard" and kind != "fan"
        return {"state": "type" if baku else "missing", "rows": [], "note": "Ukurannya baku untuk tipe ini." if baku else "Penjual tidak menulis ukurannya."}
    listed = [rows[t["key"]] for t in targets if t["key"] in rows]
    worst = max(listed, key=lambda r: RANK[r["state"]])["state"]
    lost = [t for t in targets if t["key"] not in rows and not t["soft"]]
    if worst != "same":
        return {"state": worst, "rows": listed, "note": " ".join(_say(r) for r in listed if r["state"] != "same")}
    if lost:
        return {"state": "part", "rows": listed, "note": f"{_and(r['label'] for r in listed)} cocok. {_and(t['label'] for t in lost)} tidak ditulis penjual."}
    low = [r for r in listed if r["gap"] < -LOW]
    if low:
        rest = [r["label"] for r in listed if r not in low]
        return {"state": "same", "low": True, "rows": listed, "note": (f"{_and(rest)} sama. " if rest else "") + " ".join(f"{r['label']} {_n(r['got'])} mm, di gambar {_n(r['want'])} mm, jadi tetap muat." for r in low)}
    return {"state": "same", "low": False, "rows": listed, "note": f"Sama dengan gambar: {' × '.join(_n(r['want']) for r in listed)} mm."}


def _best(c: dict, targets: list[dict[str, Any]], claims: list[dict[str, Any]]) -> dict[str, Any] | None:
    found = []
    for claim in claims:
        rated = [r for values, ts, whole in _tries(c, targets, claim) if values and (r := _rate(values, ts, claim, whole))]
        if rated:
            top = min(rated, key=lambda r: r["score"])
            if claim["strong"] or top["state"] == "same":
                found.append({**top, "claim": claim})
    return min(found, key=lambda r: r["score"]) if found else None


def _merge(c: dict, targets: list[dict[str, Any]], claims: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Klaim terbaik, dilengkapi sisi yang belum tercakup dari klaim lain."""
    rows: dict[str, dict[str, Any]] = {}
    left = list(claims)
    while left:
        need = [t for t in targets if t["key"] not in rows]
        top = _best(c, need, left) if need else None
        if not top:
            break
        left = [x for x in left if x is not top["claim"]]     # satu angka hanya boleh dipakai untuk satu sisi
        for r in top["rows"]:
            rows.setdefault(r["key"], r)
    return list(rows.values())


def _n(v: float) -> str:
    return f"{v:g}".replace(".", ",")


def _and(words: Iterable[str]) -> str:
    w = [x if i == 0 else x[0].lower() + x[1:] for i, x in enumerate(words)]
    return w[0] if len(w) == 1 else ", ".join(w[:-1]) + " dan " + w[-1]


def _say(r: dict[str, Any]) -> str:
    return f"{r['label']} {_n(r['got'])} mm, di gambar {_n(r['want'])} mm ({_n(round(abs(r['gap']), 2))} mm {'lebih besar' if r['gap'] > 0 else 'lebih kecil'}{', penjual menulisnya dalam cm bulat' if r.get('rough') else ''})."
