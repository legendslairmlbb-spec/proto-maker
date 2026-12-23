"""Perencana: spesifikasi -> komponen, rangkaian, dan daftar belanja awal.

Semua kombinasi masuk akal dibangun rangkaiannya, divalidasi, lalu dinilai
menurut harga toko, ketersediaan stok, dan kecukupan energi. Mekanisme yang sama
dipakai untuk substitusi: komponen yang habis dihindari, lalu perencanaan
diulang tanpa mengubah kode desain.
"""

from __future__ import annotations

from dataclasses import asdict
from itertools import product
from typing import Any

from ..circuit.build import build, Choice, replacement, SENSORS
from ..circuit.validate import num, validate
from ..market import store
from ..market.picker import choose
from ..registry import registry
from ..spec.schema import Spec

GROUPS = {"power": "Daya", "function": "Fungsi utama", "control": "Kendali dan sensor", "mechanical": "Casing", "hardware": "Baut, kabel, dan bahan pakai"}

SLOTS: dict[str, tuple[str, str]] = {
    "fan": ("Kipas", "function"), "light": ("Lampu LED", "function"), "pump": ("Pompa", "function"), "amp": ("Ampli Bluetooth", "function"),
    "speaker": ("Speaker", "function"), "display": ("Layar", "function"), "alarm": ("Buzzer", "function"), "servo": ("Servo", "function"), "relay": ("Relay", "function"),
    "mcu": ("Mikrokontroler", "control"), "driver": ("Modul MOSFET", "control"), "button": ("Tombol", "control"), "divider": ("Pembagi tegangan", "control"),
    "pullup": ("Resistor pull-up", "control"), "flyback": ("Dioda pengaman motor", "control"), "gland": ("Lubang kabel", "mechanical"),
    "charger": ("Charger baterai", "power"), "holder": ("Holder baterai", "power"), "cell": ("Sel baterai", "power"), "fuse": ("Sekring baterai", "power"), "solar": ("Panel surya", "power"),
    "solar_jack": ("Soket panel surya", "power"), "diode": ("Dioda panel", "power"), "switch": ("Saklar utama", "power"), "boost": ("Step-up 12 V", "power"),
    "boost5": ("Step-up 5 V", "power"), "buck": ("Step-down 5 V", "power"), "adaptor": ("Adaptor", "power"), "power_jack": ("Soket daya", "power"), "usb_port": ("Port USB-C", "power"),
    **{k: (label, "control") for k, (_, label) in SENSORS.items()},
}
# Kelas yang boleh saling menggantikan pada satu slot, bila berbeda dari kelas komponen bawaannya.
SWAP_CLASSES = {"cell": ("li_cell",), "holder": ()}

RESERVE = 50_000          # cadangan anggaran untuk bahan cetak, baut, dan kabel
FINALISTS = 12            # kombinasi yang dihitung ulang lengkap dengan ongkir


class PlanError(ValueError):
    pass


def _fans(spec: Spec, avoid: set[str]) -> list[str | None]:
    f = spec.fn("airflow")
    if not f:
        return [None]
    want = float(f.params.get("size_mm", 120))
    fans = [c for c in registry.by_class("dc_fan") if c["id"] not in avoid]
    if spec.max_dims:
        room = min(spec.max_dims.w, spec.max_dims.h) - 8
        fans = [c for c in fans if c["dims"]["w"] <= room] or fans
    if not fans:
        raise PlanError("Tidak ada kipas yang tersedia di registry untuk ukuran ini")
    nearest = min(abs(c["spec"]["size_mm"] - want) for c in fans)
    return [c["id"] for c in fans if abs(c["spec"]["size_mm"] - want) <= nearest + 0.1]


def _mcus(spec: Spec, avoid: set[str]) -> list[str | None]:
    logic = {"temp_humidity", "temp_probe", "distance", "soil_moisture", "gas", "light_level", "motion", "display", "alarm", "servo", "relay", "button"}
    if not (spec.wifi or spec.has(*logic)):
        return [None]
    out = [c["id"] for c in registry.by_class("mcu") if c["id"] not in avoid and (c["spec"].get("wifi") or not spec.wifi)]
    if not out:
        raise PlanError("Tidak ada mikrokontroler yang tersedia")
    return out


def _choices(spec: Spec, fixed: dict[str, str], avoid: set[str], cells: int | None) -> list[Choice]:
    fans, mcus = _fans(spec, avoid), _mcus(spec, avoid)
    channels = int(spec.fn("sound").params.get("channels", 2)) if spec.has("sound") else 2
    boosts = [c["id"] for c in registry.by_class("boost") if c["id"] not in avoid] or ["boost-mt3608"]
    lcd = "display-lcd1602" if "lcd" in spec.summary.lower() else "display-oled-096"
    out: list[Choice] = []
    if "battery" in spec.sources or "solar" in spec.sources:
        solars: list[str | None] = [c["id"] for c in registry.by_class("solar") if c["id"] not in avoid] if "solar" in spec.sources else [None]
        diodes = [c["id"] for c in registry.by_class("schottky") if c["id"] not in avoid] or ["diode-1n5819"]
        for fan, mcu, solar, n, boost in product(fans, mcus, solars or [None], [cells] if cells else [1, 2, 4], boosts):
            for diode in (diodes if solar else diodes[:1]):
                out.append(Choice("battery", fan=fan, mcu=mcu, solar=solar, cells=n, boost=boost, boost5=boost, diode=diode, display=lcd, speakers=channels))
    if "usb" in spec.sources and not out:
        for fan, mcu, boost in product(fans, mcus, boosts):
            out.append(Choice("usb", fan=fan, mcu=mcu, boost=boost, display=lcd, speakers=channels))
            if mcu:
                out.append(Choice("mcu_usb", fan=fan, mcu=mcu, boost=boost, display=lcd, speakers=channels))
    if "adaptor" in spec.sources and not out:
        for fan, mcu in product(fans, mcus):
            out.append(Choice("adaptor", fan=fan, mcu=mcu, display=lcd, speakers=channels))
    for ch in out:
        ch.swaps, ch.avoid = dict(fixed), sorted(avoid)
        if fixed.get("cell"):
            ch.cell = fixed["cell"]
        elif ch.cell in avoid:
            ch.cell = replacement(ch.cell, ch.avoid) or ch.cell
    # Pilihan pengguna untuk slot yang ikut dienumerasi: saring kombinasinya.
    for slot, attr in (("fan", "fan"), ("mcu", "mcu"), ("solar", "solar"), ("boost", "boost"), ("diode", "diode")):
        if fixed.get(slot):
            kept = [c for c in out if getattr(c, attr) == fixed[slot]]
            out = kept or out
    return out


def lines_of(ch: Choice, circuit) -> dict[str, dict[str, Any]]:
    """Komponen elektronik yang harus dibeli, dijumlahkan per komponen."""
    lines: dict[str, dict[str, Any]] = {}

    def put(cid: str, qty: float, slot: str) -> None:
        ln = lines.setdefault(cid, {"component_id": cid, "qty": 0, "slots": []})
        ln["qty"] += qty
        if slot not in ln["slots"]:
            ln["slots"].append(slot)

    for n in circuit.nodes.values():
        put(n.component_id, 1, n.slot)
        if n.slot == "holder":
            put(ch.cell, ch.cells, "cell")
    glands = sum(1 for n in circuit.nodes.values() if n.comp["mount"].get("via") == "gland-pg7")
    if glands:
        put("gland-pg7", glands, "gland")
    return lines


def _score(spec: Spec, ch: Choice, circuit, report: dict, cache: dict) -> tuple[float, int, list[str]]:
    cost, penalty, missing = 0, 0.0, []
    for ln in lines_of(ch, circuit).values():
        key = (ln["component_id"], ln["qty"])
        if key not in cache:
            cache[key] = store.availability(*key)
        a = cache[key]
        cost += a["cost"]
        if a["state"] == "out":
            penalty += 200_000
            missing.append(ln["component_id"])
        elif a["state"] == "review":
            penalty += 6_000
        elif a["state"] == "unknown":
            penalty += 4_000
    f = report["facts"]
    penalty += 3_000 * report["counts"]["warn"] + (5_000_000 if not report["ok"] else 0)
    if spec.runtime_h and f.get("runtime_h"):
        penalty += max(0.0, 0.95 - f["runtime_h"] / spec.runtime_h) * 400_000      # target waktu yang disebut pengguna didahulukan dari harga
    if ch.solar:
        # Panel yang hanya memberi beberapa menit pemakaian tidak layak disebut bertenaga surya.
        penalty += max(0.0, 0.85 - f["solar_hours_day"] / min(spec.runtime_h or 5, 24)) * 140_000
    if spec.budget:
        room = spec.budget - RESERVE
        penalty += max(0, cost - room) * 1.5
    if spec.max_dims and ch.arch == "battery":
        holder = registry.get(ch.holder)["dims"]
        if holder["w"] + 12 > spec.max_dims.w or holder["h"] + 12 > spec.max_dims.h:
            penalty += 80_000
    return cost + penalty, cost, missing


def plan(spec: Spec, *, fixed: dict[str, str] | None = None, avoid: set[str] | None = None, cells: int | None = None) -> dict[str, Any]:
    fixed, avoid = dict(fixed or {}), set(avoid or ())
    if not spec.functions:
        raise PlanError("Belum ada fungsi yang dikenali. Tambahkan minimal satu fungsi, misalnya kipas, lampu, sensor, atau layar.")
    cache: dict = {}
    found: list[tuple] = []
    last_error = ""
    for ch in _choices(spec, fixed, avoid, cells):
        try:
            circuit = build(spec, ch)
        except ValueError as e:
            last_error = str(e)
            continue
        report = validate(spec, ch, circuit)
        score, cost, missing = _score(spec, ch, circuit, report, cache)
        found.append((score, cost, missing, ch, circuit, report))
    if not found:
        raise PlanError(last_error or "Tidak ada kombinasi komponen yang memenuhi spesifikasi")
    # Kombinasi terbaik dihitung ulang dengan ongkir: barang yang sedikit lebih mahal bisa menang kalau satu toko.
    found.sort(key=lambda f: f[0])

    def landed(f: tuple) -> float:
        picked = choose(list(lines_of(f[3], f[4]).values()))
        bought = {x["component_id"] for x in picked["lines"] if x["listing"]}
        rest = sum(registry.get(ln["component_id"])["price"]["idr"] * ln["qty"] for ln in lines_of(f[3], f[4]).values() if ln["component_id"] not in bought)
        total = picked["goods"] + picked["shipping"] + rest
        over = max(0.0, total + RESERVE - spec.budget) * 1.5 if spec.budget else 0.0
        base_over = max(0, f[1] - (spec.budget - RESERVE)) * 1.5 if spec.budget else 0.0
        return f[0] - f[1] - base_over + total + over

    _, cost, missing, ch, circuit, report = min(found[:FINALISTS], key=landed)

    lines = lines_of(ch, circuit)
    slots = [_slot(spec, ch, circuit, report, s, ln, cache) for ln in lines.values() for s in ln["slots"]]
    order = list(SLOTS)
    group_order = list(GROUPS)
    slots.sort(key=lambda s: (group_order.index(s["group"]), order.index(s["slot"])))
    return {
        "choice": asdict(ch), "circuit": circuit.as_dict(), "validation": report, "slots": slots, "lines": list(lines.values()),
        "cost_electronics": cost, "missing": missing, "notes": _notes(spec, ch, report),
    }


def _slot(spec: Spec, ch: Choice, circuit, report: dict, slot: str, line: dict, cache: dict) -> dict[str, Any]:
    comp = registry.get(line["component_id"])
    label, group = SLOTS[slot]
    qty = ch.cells if slot == "cell" else sum(1 for n in circuit.nodes.values() if n.slot == slot and n.component_id == comp["id"]) or line["qty"]
    return {
        "slot": slot, "label": label, "group": group, "component_id": comp["id"], "qty": qty, "why": _why(spec, ch, report["facts"], slot, comp),
        "availability": cache.get((comp["id"], line["qty"])) or store.availability(comp["id"], line["qty"]),
        "options": [c["id"] for c in options_for(slot, comp, spec)],
    }


def options_for(slot: str, comp: dict, spec: Spec) -> list[dict]:
    """Komponen lain yang secara fungsi bisa mengisi slot ini (kecocokan listriknya diuji saat dipilih)."""
    if slot in ("holder", "fuse", "divider", "pullup", "flyback", "gland"):
        return []
    out = [c for c in registry.by_class(*SWAP_CLASSES.get(slot, (comp["class"],))) if c["id"] != comp["id"]]
    if slot == "fan" and spec.max_dims:
        out = [c for c in out if c["dims"]["w"] <= min(spec.max_dims.w, spec.max_dims.h) - 8]
    if slot == "mcu" and spec.wifi:
        out = [c for c in out if c["spec"].get("wifi")]
    if slot == "charger":
        out = [c for c in out if c["elec"]["protection"]]
    return out


def _why(spec: Spec, ch: Choice, f: dict, slot: str, comp: dict) -> str:
    s = comp["spec"]
    if slot == "fan":
        rail = "lewat step-up 12 V" if s["rail"] == 12 else "langsung 5 V"
        return f"Diameter {num(s['size_mm'], 0)} mm, sekitar {s['cfm']} CFM, ditenagai {rail}."
    if slot == "solar":
        return f"Mengisi sekitar {num(f['solar_wh_day'], 1)} Wh per hari, setara {num(f['solar_hours_day'], 1)} jam pemakaian."
    if slot == "holder":
        return f"{ch.cells} sel paralel, tegangan tetap 3,7 V dan kapasitas bertambah." if ch.cells > 1 else "Satu sel cukup untuk target pemakaian."
    if slot == "cell":
        return f"Menyala sekitar {num(f['runtime_h'], 1)} jam sekali cas."
    if slot == "charger":
        return "Mengecas lewat " + ("micro USB" if comp["mount"].get("port", {}).get("type") == "usb_micro" else "USB-C") + (" dan panel surya" if ch.solar else "") + ", sekaligus memutus saat baterai kosong atau korslet."
    if slot in ("boost", "boost5"):
        return f"Menaikkan 3,0–4,2 V baterai menjadi {'12' if slot == 'boost' else '5'} V." if ch.arch == "battery" else "Menaikkan 5 V USB menjadi 12 V."
    if slot == "diode":
        return f"Menahan arus balik ke panel. Rating {num(comp['elec']['i_max'], 0)} A untuk panel {num(registry.get(ch.solar)['elec']['i_mp'])} A."
    if slot == "switch":
        return f"Memutus beban {num(f['i_max_a'])} A dari sumber daya."
    if slot == "mcu":
        return ("Punya WiFi" if s.get("wifi") else "Logika 5 V, cocok untuk sensor 5 V") + f", {f.get('pins_used', 0)} fungsi terpasang."
    fixed = {
        "solar_jack": "Kabel panel bisa dilepas dari casing.", "driver": "Pin mikrokontroler tidak kuat menyalakan beban langsung.", "divider": "Menurunkan sinyal 5 V menjadi 3,3 V.",
        "fuse": "Putus lebih dulu kalau kabel baterai korslet.", "flyback": "Meredam lonjakan tegangan saat motor mati.", "pullup": "Menjaga jalur data sensor tetap stabil.", "light": "50 cm dipotong lima, menempel di dalam tutup belakang.",
        "pump": "Terendam di wadah air, kabel masuk casing lewat gland.", "display": "Menampilkan angka tanpa perlu ponsel.", "alarm": "Berbunyi cukup dengan satu pin.",
        "amp": "Menerima Bluetooth dan menggerakkan dua speaker.", "speaker": "Diameter 40 mm, 3 W per kanal.", "buck": "Menurunkan 12 V menjadi 5 V untuk elektronik.",
        "adaptor": "Sumber daya di luar casing, tegangan rendah.", "power_jack": "Kabel adaptor bisa dilepas.", "usb_port": "Colokan daya di sisi casing.", "gland": "Kabel keluar tanpa celah air.",
        "servo": "Menggerakkan tuas sampai 180 derajat.", "relay": "Menyaklar beban lain secara terpisah.", "button": "Kendali manual di panel depan.",
    }
    return fixed.get(slot, comp["name"])


def _notes(spec: Spec, ch: Choice, report: dict) -> list[str]:
    out = [f"Belum didukung otomatis: {x}." for x in spec.unsupported]
    f = report["facts"]
    if spec.runtime_h and f.get("runtime_h", 99) < spec.runtime_h * 0.95:
        out.append(f"Target {num(spec.runtime_h, 1)} jam tidak tercapai; paling lama {num(f['runtime_h'], 1)} jam dengan {ch.cells} sel.")
    if spec.has("servo"):
        out.append("Yang dirancang adalah kotak kendali dan dudukan servo. Mekanisme tuas atau tutupnya perlu dibuat sendiri.")
    if "solar" in spec.sources and "battery" not in spec.sources:
        out.append("Panel surya tetap dipasangkan dengan baterai, karena tanpa penyangga alat akan mati setiap kali awan lewat.")
    return out
