"""Membaca angka teknis dari judul listing yang berantakan.

Hasilnya hanya dipakai untuk *mencocokkan* listing dengan komponen kanonik.
Dimensi untuk gambar teknik tidak pernah diambil dari sini.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

NUM = r"(\d+(?:\.\d+)?)"
FAN_CODES = {
    "2510": (25, 10), "3010": (30, 10), "4010": (40, 10), "4020": (40, 20), "5010": (50, 10), "5012": (50, 12),
    "5015": (50, 15), "6010": (60, 10), "6015": (60, 15), "6020": (60, 20), "6025": (60, 25), "7015": (70, 15),
    "7025": (70, 25), "8015": (80, 15), "8020": (80, 20), "8025": (80, 25), "8038": (80, 38), "9025": (90, 25),
    "9225": (92, 25), "12025": (120, 25), "12038": (120, 38), "14025": (140, 25),
}

SYNONYMS = [
    # Urutan penting: "Micro USB Type C" berarti dua varian, bukan satu konektor.
    (r"\bmicro[\s\-]*usb\b|\busb[\s\-]*micro\b", " microusb "),
    (r"\b(?:usb\s*)?(?:type|tipe)[\s\-]*c\b|\busb[\s\-]*c\b", " typec "),
    (r"\b(\d)\s*x\s*18650\b", r" \1 x 18650 "),
    (r"\bp(?:a|e)?rar?all?[ea]l\b|\bparar[ea]l\b", " paralel "),
    (r"\bseries\b", " seri "),
    (r"\bdc[\s\-]*022\s?([bk])\b", r" dc022\1 dc022 "),
    (r"\bdc[\s\-]*(022|099)m?\b", r" dc\1 "),
    (r"\bhc[\s\-]*sr[\s\-]*501|\bsr[\s\-]*501", " hcsr501 sr501 "),
    (r"\bhc[\s\-]*sr[\s\-]*04\b|\bsr[\s\-]*04\b", " hcsr04 sr04 "),
    (r"\bkcd[\s\-]*1[\s\-]*101\b|\bkcd[\s\-]*101\b", " kcd101 kcd1 "),
    (r"\bkcd[\s\-]*1[\s\-]*105\b", " kcd1105 "),
    (r"\bkcd[\s\-]*1\b", " kcd1 "),
    (r"\bstep[\s\-]*up\b", " step up "),
    (r"\bli[\s\-]*ion\b|\bliion\b", " li ion "),
    (r"\b1n[\s\-]*58(19|22)\b", r" 1n58\1 "),
    (r"\bin[\s\-]*58(19|22)\b", r" in58\1 "),
]


@dataclass
class Features:
    text: str
    volts: set[float] = field(default_factory=set)
    volt_ranges: list[tuple[float, float]] = field(default_factory=list)
    ac: bool = False
    amps: set[float] = field(default_factory=set)
    watts: set[float] = field(default_factory=set)
    mah: set[int] = field(default_factory=set)
    ohms: set[float] = field(default_factory=set)
    awg: set[int] = field(default_factory=set)
    sizes: set[float] = field(default_factory=set)
    thick: set[float] = field(default_factory=set)
    screws: set[str] = field(default_factory=set)
    slots: set[int] = field(default_factory=set)
    pins: set[int] = field(default_factory=set)
    channels: set[int] = field(default_factory=set)
    pg: set[float] = field(default_factory=set)
    wiring: set[str] = field(default_factory=set)
    conn: set[str] = field(default_factory=set)
    pack: int = 1
    metres: float | None = None
    protect: bool = False
    bare: bool = False                 # disebut tegas "tanpa proteksi"
    nut: bool = False
    plug: str | None = None


def normalise(title: str) -> str:
    t = title.lower()
    t = t.replace("×", "x").replace("*", "x").replace("✕", "x").replace("–", "-").replace("—", "-").replace("Ω", " ohm")
    t = re.sub(r'(\d)\s*["”″]', r"\1 inch", t)
    t = re.sub(r"(\d),(\d)", r"\1.\2", t)
    # Kode model: huruf dan angka yang terpisah spasi atau strip disatukan (tp 4056, dht-22, esp-32).
    t = re.sub(r"\b(tp|mt|xl|lm|cn|dht|ds|mq|bh|esp|am|gy|ssd|pg|irf|ct)[\s\-]+(\d+[a-z0-9]*)\b", r"\1\2", t)
    t = re.sub(r"\bs\/d\b|\bsd\b", "-", t)
    for pat, rep in SYNONYMS:
        t = re.sub(pat, rep, t)
    t = re.sub(r"(\d+)\s*pin\b", r"\1pin", t)
    t = re.sub(r"[^\w\s.\-~/+]", " ", t)
    return re.sub(r"\s+", " ", t).strip()


def _mm(value: str, unit: str | None, fallback: str) -> float:
    v = float(value)
    return round(v * 10, 2) if (unit or fallback) == "cm" else v


def extract(title: str) -> Features:
    t = normalise(title)
    f = Features(text=t)

    # ---- tegangan ----
    for a, b in re.findall(NUM + r"\s*v?\s*[~\-]\s*" + NUM + r"\s*v(?:olt|dc)?(?![a-z])", t):
        lo, hi = float(a), float(b)
        if lo < hi <= 100:
            f.volt_ranges.append((lo, hi))
    ranged = {v for r in f.volt_ranges for v in r}
    for m in re.finditer(r"(?<![\d.])" + NUM + r"\s*v(?:olt|dc|ac)?(?![a-z])", t):
        v = float(m.group(1))
        before = t[max(0, m.start() - 4): m.start()]
        if v >= 100 or m.group(0).endswith("ac") or re.search(r"\bac\s*$", before) and v > 48:
            f.ac = True
        elif v not in ranged or not f.volt_ranges:
            f.volts.add(v)
    if re.search(r"\b(ac|vac)\b", t) and f.ac:
        f.ac = True

    # ---- arus, daya, kapasitas ----
    f.amps = {float(x) for x in re.findall(r"(?<![\d.])" + NUM + r"\s*(?:a|amp|amper|ampere)\b", t)}
    f.amps |= {float(x) / 1000 for x in re.findall(r"(?<![\d.])(\d+)\s*ma\b", t)}
    f.watts = {float(x) for x in re.findall(r"(?<![\d.])" + NUM + r"\s*(?:wp|watt|wat|w)(?![a-z])", t)}
    f.mah = {int(x) for x in re.findall(r"(\d{3,5})\s*mah\b", t)}
    f.ohms = {float(x) for x in re.findall(NUM + r"\s*(?:ohm|r)\b", t)}
    f.awg = {int(x) for x in re.findall(r"\bawg\s*(\d{1,2})\b", t)} | {int(x) for x in re.findall(r"\b(\d{1,2})\s*awg\b", t)}

    # ---- ukuran ----
    consumed: list[tuple[int, int]] = []
    triple = re.compile(NUM + r"\s*(mm|cm)?\s*x\s*" + NUM + r"\s*(mm|cm)?(?:\s*x\s*" + NUM + r"\s*(mm|cm)?)?(?!\d)")
    for m in triple.finditer(t):
        a, ua, b, ub, c, uc = m.groups()
        nums = [float(x) for x in (a, b, c) if x]
        unit = ua or ub or uc
        fallback = "cm" if max(nums) <= 30 else "mm"
        A, B = _mm(a, unit, fallback), _mm(b, unit, fallback)
        if abs(A - B) <= 3:
            f.sizes.add(A)
            if c:
                f.thick.add(_mm(c, unit, fallback))
        elif B <= 40 < A <= 200:
            f.sizes.add(A)
            f.thick.add(B)
        consumed.append(m.span())
    for code, (s, d) in FAN_CODES.items():
        if re.search(rf"(?<!\d){code}(?!\d)", t):
            f.sizes.add(float(s))
            f.thick.add(float(d))
    for m in re.finditer(r"\btebal\s*" + NUM + r"\s*(mm|cm)", t):
        f.thick.add(_mm(m.group(1), m.group(2), "mm"))
        consumed.append(m.span())
    for m in re.finditer(r"(?<![\d.])" + NUM + r"\s*(mm|cm)\b", t):
        if not any(a <= m.start() < b for a, b in consumed):
            f.sizes.add(_mm(m.group(1), m.group(2), "mm"))
    for x in re.findall(NUM + r"\s*inch\b", t):
        f.sizes.add(round(float(x) * 25.4, 1))

    # ---- mekanik ----
    screw_word = re.search(r"\b(baut|bolt|sekrup|skrup|screw|mur)\b", t)
    f.screws = {f"{float(a):g}x{b}" for a, b in re.findall(r"\bm\s?(\d(?:\.\d)?)\s*(?:mm)?\s*x\s*(\d{1,3})(?:\s*mm)?\b", t)}
    if screw_word:
        f.screws |= {f"{a}x{b}" for a, b in re.findall(r"(?<![\d.xm])(\d\.\d(?=\s*x\s*\d{1,2}\b)|\d(?=\s*x\s*\d{2,3}))\s*x\s*(\d{1,3})(?:\s*mm)?\b", t)}
    f.nut = bool(re.search(r"\b(mur|nut)\b", t))

    # ---- hitungan ----
    for a, b in re.findall(r"\b(\d)\s*-\s*(\d)\s*slot\b", t):
        f.slots |= set(range(int(a), int(b) + 1))
    f.slots |= {int(x) for x in re.findall(r"\b(\d)\s*(?:slot|ch|cell|sel)\b", t)}
    f.slots |= {int(x) for x in re.findall(r"\bslot\s*(\d)\b(?!\s*x)", t)}
    f.slots |= {int(x) for x in re.findall(r"\b(\d)\s*x\s*18650\b", t)}
    for group in re.findall(r"((?:\b\d\s+)+)(\d)pin\b", t):
        f.pins |= {int(x) for x in group[0].split()}
    f.pins |= {int(x) for x in re.findall(r"\b(\d{1,2})(?:pin|\s*kaki|\s*p)\b", t)}
    f.channels = {int(x) for x in re.findall(r"\b(\d{1,2})\s*(?:channel|chanel|kanal|ch)\b", t)}
    for group in re.findall(r"\bpg\s*((?:\d+(?:\.\d)?\s*)+)", t):
        f.pg |= {float(x) for x in group.split()}
    pack = re.findall(r"\bisi\s*(\d{1,4})\b", t) or re.findall(r"\b(\d{1,4})\s*(?:pcs|pc|buah|biji)\b", t)
    if pack:
        f.pack = max(1, int(pack[0]))
    metre = re.findall(r"(?<![\d.])" + NUM + r"\s*(?:meter|mtr)\b", t)
    if metre:
        f.metres = float(metre[0])

    # ---- penanda ----
    if re.search(r"\bparalel\b", t):
        f.wiring.add("parallel")
    if re.search(r"\bseri\b", t):
        f.wiring.add("series")
    for c in ("typec", "microusb"):
        if re.search(rf"\b{c}\b", t):
            f.conn.add(c)
    f.bare = bool(re.search(r"\b(?:tanpa|no|non|without|w/o|belum ada)\s+(?:\w+\s+)?prote[kc]\w*", t))
    f.protect = not f.bare and bool(re.search(r"\b(prote[kc]\w*|bms|dw01)\b", t))
    if re.search(r"\b5\.5\s*(?:mm)?\s*x\s*2\.1|\b2\.1\s*(?:mm)?\s*x\s*5\.5", t):
        f.plug = "5.5x2.1"
    return f
