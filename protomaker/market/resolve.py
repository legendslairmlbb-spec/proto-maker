"""Entity resolution: judul listing -> canonical_id dengan skor keyakinan dan alasannya.

Aturannya deterministik supaya hasilnya bisa dijelaskan dan diuji. LLM (bila
diaktifkan) hanya memilih di antara kandidat yang skornya mengambang, dan tidak
pernah menyumbang angka dimensi.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

from .features import Features, extract

ACCEPT = 0.78   # dipakai otomatis
REVIEW = 0.50   # ditampilkan untuk dicek manusia


@dataclass
class Match:
    component_id: str
    confidence: float
    status: str                       # accept | review | reject
    reasons: list[str] = field(default_factory=list)
    issues: list[str] = field(default_factory=list)
    needs_variant: bool = False
    variant: str | None = None
    variant_out: bool = False

    def as_dict(self) -> dict[str, Any]:
        return self.__dict__.copy()


def _has(text: str, token: str) -> bool:
    token = token.strip().lower()
    return re.search(rf"(?<![a-z0-9]){re.escape(token)}(?![a-z0-9])", text) is not None


def _label(name: str, spec: dict, unit: str = "") -> str:
    names = {
        "size": "ukuran", "volt": "tegangan", "thick": "tebal", "watt": "daya", "mah": "kapasitas", "slots": "jumlah slot",
        "awg": "ukuran kabel", "screw": "ukuran baut", "conn": "konektor", "protect": "proteksi baterai", "wiring": "rangkaian",
        "pins": "jumlah pin", "plug": "ukuran colokan", "amp": "arus", "ohm": "impedansi", "channel": "jumlah kanal", "nut": "mur", "pg": "ukuran PG",
    }
    return names.get(name, name)


def _show(name: str, value: Any) -> str:
    unit = {"size": " mm", "thick": " mm", "volt": " V", "watt": " W", "mah": " mAh", "amp": " A", "ohm": " Ω", "awg": " AWG"}.get(name, "")
    if isinstance(value, bool):
        return "ada" if value else "tidak ada"
    if isinstance(value, float) and value.is_integer():
        value = int(value)
    if isinstance(value, str):
        return {"typec": "USB-C", "microusb": "micro USB", "parallel": "paralel", "series": "seri"}.get(value, value) + unit
    return f"{str(value).replace('.', ',')}{unit}"


def compare(name: str, spec: dict, f: Features) -> tuple[str, str]:
    """Bandingkan satu atribut. Hasil: match | multi | missing | conflict, plus keterangan."""
    want = spec.get("v")
    options = [want, *spec.get("alt", [])]
    tol = spec.get("tol", 0)

    def near(x: float) -> bool:
        return any(isinstance(o, (int, float)) and abs(x - o) <= max(tol * o, 2.5 if name == "size" else 0.05) for o in options)

    if name == "amp" and "max" in spec:
        if not f.amps:
            return "missing", ""
        worst = max(f.amps)
        if worst > spec["max"]:
            return "conflict", f"arus {_show('amp', worst)} melebihi rancangan ({_show('amp', spec['max'])})"
        return "match", f"arus {_show('amp', worst)}"

    if name == "volt":
        if any(lo - 0.05 <= want <= hi + 0.05 for lo, hi in f.volt_ranges):
            return "match", f"tegangan {_show('volt', want)} masuk rentang"
        found: set = set(f.volts)
        if not found:
            if f.ac:
                return "conflict", "untuk listrik AC 220 V"
            if want == 5 and _has(f.text, "usb"):
                return "match", "kabel USB 5 V"
            return "missing", ""
        hits = {x for x in found if near(x)}
        if not hits:
            return "conflict", f"tegangan {', '.join(_show('volt', x) for x in sorted(found))}, bukan {_show('volt', want)}"
        others = {x for x in found - hits if not (want == 3.7 and x in (4.2, 3.6))}
        if (others or f.ac) and not f.volt_ranges:
            return "multi", "beberapa pilihan tegangan"
        return "match", f"tegangan {_show('volt', want)}"

    source: dict[str, Any] = {
        "size": f.sizes, "thick": f.thick, "watt": f.watts, "mah": f.mah, "ohm": f.ohms, "awg": f.awg, "screw": f.screws,
        "slots": f.slots, "pins": f.pins, "channel": f.channels, "pg": f.pg, "conn": f.conn, "wiring": f.wiring, "amp": f.amps,
    }
    if name == "protect" and f.bare:
        return "conflict", "disebut tanpa proteksi"
    if name in ("protect", "nut"):
        return ("match", f"{_label(name, spec)} disebut") if getattr(f, name) else ("missing", "")
    if name == "plug":
        return ("match", "colokan 5,5 × 2,1 mm") if f.plug == want else ("missing", "")

    found = set(source[name])
    if name == "size":
        found = {x for x in found if x >= 20 or want < 20}
    if not found:
        return "missing", ""
    if isinstance(want, (int, float)) and not isinstance(want, bool):
        hits = {x for x in found if near(float(x))}
    else:
        hits = {x for x in found if x in options}
    if not hits:
        shown = ", ".join(_show(name, x) for x in sorted(found)[:3])
        return "conflict", f"{_label(name, spec)} {shown}, bukan {_show(name, want)}"
    if found - hits:
        return "multi", f"beberapa pilihan {_label(name, spec)}"
    return "match", f"{_label(name, spec)} {_show(name, want)}"


def score(title: str, component: dict, features: Features | None = None) -> Match:
    f = features or extract(title)
    rules = component["match"]
    cid = component["id"]

    for group in rules["name"]:
        if not any(_has(f.text, tok) for tok in group):
            return Match(cid, 0.05, "reject", issues=[f"judul tidak menyebut “{group[0]}”"])
    bad = [w for w in rules.get("reject", []) if _has(f.text, w)]
    if bad:
        return Match(cid, 0.12, "reject", issues=[f"barang lain: “{bad[0].strip()}”"])

    attrs: dict[str, dict] = dict(rules.get("attrs", {}))
    elec = component.get("elec", {})
    if elec.get("type") == "load" and component["class"] == "dc_fan" and "amp" not in attrs:
        attrs["amp"] = {"max": round(elec["i_max"] * 1.5, 2)}

    prefer = rules.get("prefer", [])
    liked = sum(_has(f.text, w) for w in prefer) / max(1, min(3, len(prefer)))
    bonus = 0.05 * min(1.0, liked)

    reasons, issues = [f"nama cocok: {component['short']}"], []
    cap, needs_variant = 0.99, False
    crit_seen = crit_missing = 0
    if attrs:
        weight_sum = sum(2.0 if a.get("crit") else 1.0 for a in attrs.values())
        total = 0.0
        for name, spec in attrs.items():
            crit = bool(spec.get("crit"))
            state, note = compare(name, spec, f)
            crit_seen += crit
            w = (2.0 if crit else 1.0) / weight_sum
            if state == "match":
                total += w
                reasons.append(note)
            elif state == "multi":
                total += 0.5 * w
                issues.append(note + ", pilih varian yang tepat")
                needs_variant = True
                if crit:
                    cap = min(cap, 0.70)
            elif state == "missing":
                total += (0.35 if crit else 0.6) * w
                if crit:
                    crit_missing += 1
                    cap = min(cap, 0.62)
                    issues.append(f"{_label(name, spec)} tidak disebut di judul")
            else:
                issues.append(note)
                cap = min(cap, 0.25 if crit else 0.50 - 0.01)
        value = 0.55 + 0.40 * total + bonus
        if crit_seen and crit_missing == crit_seen:
            cap = min(cap, 0.45)   # nama umum saja ("kabel", "baterai") tidak cukup jadi kandidat
    else:
        value = 0.90 + bonus

    conf = round(min(value, cap), 3)
    status = "accept" if conf >= ACCEPT else "review" if conf >= REVIEW else "reject"
    return Match(cid, conf, status, reasons, issues, needs_variant)


def _odd(component: dict, text: str) -> tuple[str | None, bool]:
    """(bentuk lain yang disebut, apakah bentuk yang benar disebut juga)."""
    for rule in component["match"].get("odd", []):
        ours = bool(rule.get("unless") and re.search(rule["unless"], text, re.I))
        if re.search(rule["text"], text, re.I) or ours:
            return (None if ours else rule["say"]), ours
    return None, False


def other_shape(component: dict, title: str, variant: str | None = None, variants: list[dict] | None = None) -> str | None:
    """Bentuk lain yang terang-terangan disebut penjual, misalnya MT3608 berport USB padahal di gambar tidak. None kalau tidak ada."""
    if variant:
        say, ours = _odd(component, variant)
        if say or ours or any(_odd(component, v["name"])[0] for v in variants or []):
            return say                                        # variannya yang membedakan bentuk, jadi judulnya tidak dipakai
    return _odd(component, title)[0]


def refine_with_variants(match: Match, component: dict, variants: list[dict]) -> Match:
    """Halaman produk memberi nama varian. Kalau satu varian cocok penuh, keraguan hilang."""
    if not variants or match.confidence < 0.3:
        return match
    attrs = component["match"].get("attrs", {})
    best: tuple[int, int, dict] | None = None
    sold_out: str | None = None
    alike = [v for v in variants if not _odd(component, v["name"])[0]]
    if len(alike) == 1 < len(variants):                       # hanya satu varian yang bentuknya sama dengan gambar
        if alike[0].get("available", True):
            best = (0, 0, alike[0])
        else:
            return Match(**{**match.as_dict(), "variant": alike[0]["name"], "variant_out": True, "issues": [f"varian “{alike[0]['name']}” sedang habis"]})
    for v in alike:
        f = extract(v["name"])
        states = {n: compare(n, s, f)[0] for n, s in attrs.items()}
        if any(s == "conflict" for s in states.values()):
            continue
        hits = sum(s == "match" for s in states.values())
        if hits and not v.get("available", True):
            sold_out = v["name"]
            continue
        if hits and (best is None or (hits, -len(v["name"])) > (best[0], best[1])):
            best = (hits, -len(v["name"]), v)
    out = Match(**match.as_dict())
    if best is None:
        if sold_out and match.needs_variant:
            out.variant, out.variant_out = sold_out, True
            out.issues = [f"varian “{sold_out}” sedang habis"]
        return out
    out.variant = best[2]["name"]
    if out.needs_variant:
        out.needs_variant = False
        out.confidence = max(out.confidence, 0.90)
        out.status = "accept"
        out.issues = [i for i in out.issues if "pilih varian" not in i]
        out.reasons.append(f"varian “{out.variant}” cocok")
    if not best[2].get("selected"):
        out.issues.append(f"harga yang terbaca milik varian lain, cek harga “{out.variant}”")
    return out


def resolve(title: str, components: list[dict], limit: int = 5) -> list[Match]:
    """Peringkat semua komponen untuk satu judul."""
    f = extract(title)
    found = [score(title, c, f) for c in components if c["match"]["name"]]
    found = [m for m in found if m.confidence >= 0.2]
    found.sort(key=lambda m: -m.confidence)
    return found[:limit]
