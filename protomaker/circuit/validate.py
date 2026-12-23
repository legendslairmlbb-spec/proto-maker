"""Validator kelistrikan deterministik. Tidak ada LLM di sini, hanya aritmetika.

Setiap pemeriksaan menghasilkan angka, batas, dan kalimat yang bisa dibaca
pengguna. Status: pass | warn | fail | info.
"""

from __future__ import annotations

from typing import Any

from .. import config
from ..registry import registry
from ..spec.schema import Spec
from .build import FUSE_FROM, V_BAT_LOW, V_BAT_TYP, Choice
from .graph import Circuit

# Porsi waktu menyala, untuk menghitung daya tahan baterai secara wajar.
DUTY = {"pump": 0.01, "alarm": 0.02, "servo": 0.02, "relay": 0.2}
USABLE = 0.9            # porsi kapasitas sel yang dipakai sebelum proteksi memutus
SOLAR_DERATE = 0.75     # debu, sudut, panas, dan daya label yang optimistis
WIRE_MAX = 5.0          # A, kabel silikon AWG 22 pendek


def num(x: float, d: int = 2) -> str:
    s = f"{x:.{d}f}".rstrip("0").rstrip(".") if d else f"{x:.0f}"
    return s.replace(".", ",")


class Report:
    def __init__(self) -> None:
        self.items: list[dict[str, Any]] = []

    def add(self, cid: str, status: str, title: str, detail: str, value: float | None = None, limit: float | None = None, unit: str = "") -> None:
        self.items.append({"id": cid, "status": status, "title": title, "detail": detail, "value": None if value is None else round(value, 3),
                           "limit": None if limit is None else round(limit, 3), "unit": unit})

    def limit(self, cid: str, title: str, value: float, limit: float, unit: str, detail: str, warn_at: float = 0.85) -> None:
        status = "fail" if value > limit * 1.0001 else "warn" if value > limit * warn_at else "pass"
        self.add(cid, status, title, detail, value, limit, unit)

    def pair(self, cid: str, title: str, steady: tuple[float, float], peak: tuple[float, float], detail: str) -> None:
        """Arus terus-menerus dan lonjakan sesaat punya batas sendiri. Yang paling dekat ke batasnya menentukan status."""
        value, limit = max((steady, peak), key=lambda x: x[0] / x[1])
        status = "fail" if value > limit * 1.0001 else "warn" if value > limit * 0.9 else "pass"
        self.add(cid, status, title, f"{detail} Terus-menerus {num(steady[0])} A dari batas {num(steady[1])} A, puncak sesaat {num(peak[0])} A dari batas {num(peak[1])} A.", value, limit, "A")


def _supply_net(c: Circuit, ref: str):
    """Net daya sebuah beban. Beban di belakang MOSFET ditelusuri sampai rel asalnya."""
    pin = next((p["name"] for p in c.nodes[ref].comp["pins"] if p["kind"] == "pwr"), None)
    net = c.net_of(ref, pin) if pin else None
    if net and net.id.endswith("_OUT"):
        q = net.id[: -len("_OUT")]
        return c.net_of(q, "VIN+")
    return net


def validate(spec: Spec, ch: Choice, c: Circuit) -> dict[str, Any]:
    r = Report()
    nodes = c.nodes
    mcu = next((n for n in nodes.values() if n.elec["type"] == "mcu"), None)

    # ------------------------------------------------ struktur sambungan
    problems = []
    for n in nodes.values():
        for p in n.comp["pins"]:
            if p["kind"] in ("pwr", "gnd", "in+", "in-", "out+", "out-", "bat+", "bat-", "sda", "scl", "spk+", "spk-") and c.net_of(n.ref, p["name"]) is None:
                if n.elec["type"] == "converter" and p["kind"] == "out-":
                    continue
                if n.elec["type"] == "charger" and p["kind"] in ("in+", "in-") and not ch.solar and n.comp["mount"].get("port"):
                    continue          # dicas lewat port USB di papannya sendiri
                problems.append(f"{n.ref} {p['name']}")
    # Pada `mcu_usb`, rel 5 V bersumber dari port USB papan, jadi boleh hanya berisi satu pin.
    lonely = [n.name for n in c.nets.values() if len(n.pins) < 2 and not (n.id == "V5" and ch.arch == "mcu_usb")]
    r.add("connected", "fail" if problems or lonely else "pass", "Semua pin daya tersambung",
          "Belum tersambung: " + ", ".join(problems + lonely) if problems or lonely else f"{sum(len(n.pins) for n in c.nets.values())} titik pada {len(c.nets)} sambungan, tidak ada pin daya yang menggantung.")

    plus, minus = {"pwr", "in+", "out+", "bat+", "sda", "scl"}, {"gnd", "in-", "out-", "bat-"}
    shorts = []
    for net in c.nets.values():
        kinds = {next((p["kind"] for p in nodes[ref].comp["pins"] if p["name"] == pin), "") for ref, pin in net.pins}
        if kinds & plus and kinds & minus:
            shorts.append(net.name)
    r.add("short", "fail" if shorts else "pass", "Tidak ada hubung singkat", "Plus dan minus bertemu di: " + ", ".join(shorts) if shorts else "Tidak ada sambungan yang mempertemukan plus dan minus.")

    # ------------------------------------------------ arus tiap rel
    typ: dict[str, float] = {}
    peak: dict[str, float] = {}
    average: dict[str, float] = {}
    bad_v, checked_v = [], 0
    extra_mcu_t = extra_mcu_m = 0.0
    for n in nodes.values():
        e = n.elec
        if e["type"] not in ("load", "mcu"):
            continue
        net = _supply_net(c, n.ref)
        if net is None:                       # buzzer: arusnya lewat pin mikrokontroler
            extra_mcu_t += e["i_typ"] * DUTY.get(n.slot, 1)
            extra_mcu_m += e["i_max"]
            continue
        checked_v += 1
        lo, hi = net.v or (0, 0)
        self_powered = ch.arch == "mcu_usb" and e["type"] == "mcu"
        if self_powered:
            pass
        elif lo < e["v_min"] - (0.55 if net.id == "VSW" else 0.0) or hi > e["v_max"] + 1e-6:
            bad_v.append(f"{n.label} butuh {num(e['v_min'])}–{num(e['v_max'])} V, mendapat {num(lo)}–{num(hi)} V")
        typ[net.id] = typ.get(net.id, 0) + e["i_typ"]
        average[net.id] = average.get(net.id, 0) + e["i_typ"] * DUTY.get(n.slot, 1)
        peak[net.id] = peak.get(net.id, 0) + e["i_max"]
    if mcu is not None:
        home = _supply_net(c, mcu.ref).id
        for table, add in ((typ, extra_mcu_t), (average, extra_mcu_t), (peak, extra_mcu_m)):
            table[home] = table.get(home, 0) + table.get("V33", 0) + add
    r.add("voltage", "fail" if bad_v else "pass", "Tegangan setiap beban cocok", "; ".join(bad_v) if bad_v else f"{checked_v} beban menerima tegangan di dalam rentang kerjanya.")

    # ------------------------------------------------ konverter
    rail_of_out = {}
    for n in nodes.values():
        if n.elec["type"] != "converter":
            continue
        e = n.elec
        out = c.net_of(n.ref, next(p["name"] for p in n.comp["pins"] if p["kind"] == "out+"))
        src = c.net_of(n.ref, next(p["name"] for p in n.comp["pins"] if p["kind"] == "in+"))
        rail_of_out[out.id] = src.id
        v_lo = V_BAT_LOW if src.id == "VSW" else src.v[0]
        v_mid = V_BAT_TYP if src.id == "VSW" else (src.v[0] + src.v[1]) / 2
        p_t, p_m, p_a = n.set_v * typ.get(out.id, 0), n.set_v * peak.get(out.id, 0), n.set_v * average.get(out.id, 0)
        i_t, i_m = p_t / e["eff"] / v_mid, p_m / e["eff"] / v_lo
        typ[src.id] = typ.get(src.id, 0) + i_t
        average[src.id] = average.get(src.id, 0) + p_a / e["eff"] / v_mid
        peak[src.id] = peak.get(src.id, 0) + i_m
        in_range = e["v_in_min"] <= v_lo and src.v[1] <= e["v_in_max"] and e["v_out_min"] <= n.set_v <= e["v_out_max"]
        ratio = n.set_v > src.v[1] if e["topology"] == "boost" else n.set_v + e.get("v_drop", 1.5) <= src.v[0]
        r.add(f"{n.ref}_range", "pass" if in_range and ratio else "fail", f"{n.label} bekerja di rentangnya",
              f"Masuk {num(v_lo)}–{num(src.v[1])} V, keluar {num(n.set_v)} V. Modul menerima {num(e['v_in_min'])}–{num(e['v_in_max'])} V.")
        if e["topology"] == "boost":
            r.pair(f"{n.ref}_current", f"Arus masuk {n.label[0].lower() + n.label[1:]}", (p_t / e["eff"] / v_lo, e["i_in_cont"]), (i_m, e["i_in_peak"]),
                   f"Dihitung pada {num(v_lo)} V dengan efisiensi {num(e['eff'] * 100, 0)}%.")
        else:
            r.pair(f"{n.ref}_current", f"Arus keluar {n.label[0].lower() + n.label[1:]}", (typ.get(out.id, 0), e["i_out_cont"]), (peak.get(out.id, 0), e["i_out_peak"]), f"Jumlah beban di rel {num(n.set_v)} V.")

    # ------------------------------------------------ sumber
    facts: dict[str, Any] = {"rails": {}}
    main = "VSW" if ch.arch == "battery" else "V12" if ch.arch == "adaptor" else "V5"
    i_main_t, i_main_m = typ.get(main, 0), peak.get(main, 0)
    v_main = V_BAT_TYP if main == "VSW" else 12.0 if main == "V12" else 5.0
    p_typ = average.get(main, 0) * v_main
    facts.update(p_typ_w=round(i_main_t * v_main, 2), p_avg_w=round(p_typ, 3), p_max_w=round(i_main_m * (V_BAT_LOW if main == "VSW" else v_main), 2), i_max_a=round(i_main_m, 3))

    switch = next((n for n in nodes.values() if n.slot == "switch"), None)
    if switch:
        r.limit("switch", "Arus lewat saklar", i_main_m, switch.elec["i_max"], "A", "Rating AC 6 A pada KCD1 diturunkan menjadi 3 A untuk arus DC.")
    r.limit("wire", "Arus kabel daya AWG 22", i_main_m, WIRE_MAX, "A", "Kabel silikon AWG 22 aman sampai sekitar 5 A pada panjang pendek.")

    if ch.arch == "battery":
        charger = next(n for n in nodes.values() if n.slot == "charger")
        e = charger.elec
        r.pair("charger_out", "Arus keluar papan charger", (i_main_t, e["i_out_cont"]), (i_main_m, e["i_trip"] * 0.85), f"Proteksi memutus di sekitar {num(e['i_trip'])} A.")
        r.add("protection", "pass" if e["protection"] else "fail", "Proteksi baterai",
              "Papan charger memutus saat baterai kosong, kelebihan arus, atau korslet." if e["protection"] else "Charger ini tidak punya proteksi. Baterai Li-ion tidak boleh dipakai tanpa proteksi.")
        same = c.net_of(charger.ref, "B−") is c.net_of(charger.ref, "OUT−") if e["protection"] else False
        r.add("low_side", "fail" if same else "pass", "B− dan OUT− terpisah", "B− tersambung ke OUT−, sehingga proteksi tidak bekerja." if same else "Minus baterai hanya ke B−. Minus beban ke OUT−, supaya proteksi bisa memutus.")
        cell = registry.get(ch.cell)
        amp_h = cell["spec"]["mah"] / 1000
        r.limit("cell_current", "Arus tiap sel baterai", i_main_m / ch.cells, cell["elec"]["i_max"], "A", f"{ch.cells} sel berbagi {num(i_main_m)} A.")
        e_wh = ch.cells * amp_h * V_BAT_TYP * USABLE
        runtime = e_wh / p_typ if p_typ else 0
        facts.update(cells=ch.cells, battery_wh=round(e_wh, 1), runtime_h=round(runtime, 1), usb_charge_h=round(ch.cells * amp_h / e["i_charge"] * 1.2, 1))
        target = spec.runtime_h
        if target:
            status = "pass" if runtime >= target * 0.95 else "warn"
            r.add("runtime", status, "Lama menyala sekali cas", f"{num(e_wh, 1)} Wh ÷ {num(p_typ, 1)} W = {num(runtime, 1)} jam. Target {num(target, 1)} jam.", runtime, target, "jam")
        fuse = next((n for n in nodes.values() if n.slot == "fuse"), None)
        if fuse:
            rated = fuse.elec["i_rated"]
            ok = i_main_m * 1.25 <= rated <= WIRE_MAX
            r.add("fuse", "pass" if ok else "fail", "Sekring baterai", f"Sekring {num(rated)} A tahan terhadap arus puncak {num(i_main_m)} A dan putus sebelum kabel {num(WIRE_MAX)} A terlalu panas." if ok
                  else f"Sekring {num(rated)} A harus di atas {num(i_main_m * 1.25)} A dan tidak melebihi batas kabel {num(WIRE_MAX)} A.", i_main_m * 1.25, rated, "A")
        elif ch.cells >= FUSE_FROM:
            r.add("fuse", "fail", "Sekring baterai", f"{ch.cells} sel paralel bisa mengalirkan arus sangat besar saat korslet sebelum papan proteksi. Butuh sekring di kabel plus holder.")

        if ch.solar:
            pv = next(n for n in nodes.values() if n.slot == "solar").elec
            d = next(n for n in nodes.values() if n.slot == "diode").elec
            r.limit("diode", "Arus dioda panel", pv["i_mp"] * 1.25, d["i_max"], "A", f"Panel {num(pv['i_mp'])} A ditambah cadangan 25%.", warn_at=0.95)
            r.limit("solar_voltage", "Tegangan panel ke charger", pv["v_oc"] - 0.3, e["v_in_max"], "V", f"Tegangan panel tanpa beban {num(pv['v_oc'])} V dikurangi dioda.", warn_at=0.98)
            sun = config.settings()["energy"]["sun_hours"]
            i_ch = min(pv["i_mp"], e["i_charge"])
            wh = (i_ch * V_BAT_TYP if e["linear"] else pv["p_w"] * 0.9) * sun * SOLAR_DERATE
            hours = wh / p_typ if p_typ else 0
            facts.update(solar_w=pv["p_w"], solar_wh_day=round(wh, 1), solar_hours_day=round(hours, 1), sun_hours=sun)
            want = min(target or 5, 24)
            status = "pass" if hours >= want * 0.85 else "info" if hours >= want * 0.4 else "warn"
            r.add("solar", status, "Tenaga surya per hari", f"Panel {num(pv['p_w'], 0)} W dengan {num(sun, 1)} jam matahari puncak mengisi {num(wh, 1)} Wh, cukup untuk {num(hours, 1)} jam. Sisanya lewat USB-C.", hours, want, "jam")
            r.add("dual_input", "info", "Panel dan USB jangan bersamaan", "Dioda mencegah arus USB masuk ke panel, tetapi tegangan panel bisa naik ke port USB. Cabut panel saat mengecas lewat USB.")
        r.add("heat", "info", "Panas papan charger", f"Charger linear membuang sampai {num((5 - 3.5) * e['i_charge'], 1)} W saat cas {num(e['i_charge'], 0)} A. Casing diberi lubang udara di belakang papannya.") if e.get("linear") else None

    elif ch.arch == "mcu_usb":
        r.limit("usb_budget", "Arus dari port USB papan", i_main_m, 0.5, "A", "Batas aman jalur 5 V papan mikrokontroler dan port USB biasa.")
    elif ch.arch == "usb":
        r.limit("usb_budget", "Arus dari adaptor USB", i_main_m, 2.0, "A", "Pakai adaptor USB minimal 5 V 2 A.")
    elif ch.arch == "adaptor":
        ps = next(n for n in nodes.values() if n.slot == "adaptor").elec
        r.limit("adaptor", "Arus adaptor 12 V", i_main_m, ps["i_max"], "A", "Jumlah arus puncak semua beban.")
        jack = next(n for n in nodes.values() if n.slot == "power_jack").elec
        r.limit("jack", "Arus soket DC", i_main_m, jack["i_max"], "A", "Rating soket DC-022B 3 A.")

    # ------------------------------------------------ mikrokontroler
    if mcu is not None:
        over = [n.name for n in c.nets.values() if n.kind == "signal" and n.v and n.v[1] > mcu.elec["v_in_tol"] + 1e-6 and any(ref == mcu.ref for ref, _ in n.pins)]
        r.add("logic", "fail" if over else "pass", "Tegangan sinyal aman untuk pin", "Melebihi batas pin: " + ", ".join(over) if over else f"Semua sinyal masuk ≤ {num(mcu.elec['v_in_tol'])} V." + (" Sinyal 5 V diturunkan dengan pembagi 1 kΩ dan 2 kΩ." if any(n.slot == "divider" for n in nodes.values()) else ""))
        addr = [s.get("addr") for n in nodes.values() for s in n.elec.get("signals", []) if s["need"] == "i2c"]
        r.add("i2c", "fail" if len(set(addr)) < len(addr) else "pass", "Alamat I2C tidak bentrok", "Alamat ganda: " + ", ".join(addr) if len(set(addr)) < len(addr) else ", ".join(addr) + (" berbeda semua." if len(addr) > 1 else " satu-satunya perangkat di jalur I2C.")) if addr else None
        lcd = next((n for n in nodes.values() if n.component_id == "display-lcd1602"), None)
        if lcd and mcu.elec["v_logic"] < 4:
            r.add("lcd_level", "warn", "Level I2C LCD", "Backpack LCD menarik I2C ke 5 V. Pilih layar OLED, atau pasang level shifter.")
        used = len(c.pin_map)
        facts["pins_used"] = used
    induct = [n for n in nodes.values() if n.elec.get("inductive") and n.slot == "pump"]
    if induct:
        ok = any(n.slot == "flyback" for n in nodes.values())
        r.add("flyback", "pass" if ok else "warn", "Dioda pengaman motor", "Dioda dipasang terbalik di kutub pompa untuk menahan lonjakan saat motor mati." if ok else "Motor perlu dioda pengaman supaya lonjakan tegangan tidak merusak driver.")

    for net in c.nets.values():
        base = net.id if net.id in typ or net.id in peak else {"VBAT": "VSW", "BATP": "VSW", "BATF": "VSW", "VADP": "V12", "VBUS": "V5"}.get(net.id)
        if base:
            net.i_typ, net.i_max = typ.get(base, 0), peak.get(base, 0)
        elif net.id in ("PVP", "VIN", "GNDIN") and ch.solar:
            net.i_typ = net.i_max = next(n for n in nodes.values() if n.slot == "solar").elec["i_mp"]
        elif net.id.endswith(("_OUT", "_RET")):               # kabel di belakang MOSFET membawa arus bebannya
            load = [nodes[r].elec for r in {r for r, _ in net.pins} if nodes[r].elec["type"] == "load"]
            net.i_typ, net.i_max = sum(e["i_typ"] for e in load), sum(e["i_max"] for e in load)
    c.nets["GND"].i_max, c.nets["GND"].i_typ = i_main_m, i_main_t
    for k in ("BATN",):
        if k in c.nets:
            c.nets[k].i_max, c.nets[k].i_typ = i_main_m, i_main_t
    facts["rails"] = {k: {"v": list(c.nets[k].v), "i_typ": round(typ.get(k, 0), 3), "i_max": round(peak.get(k, 0), 3)} for k in ("VSW", "V5", "V12", "V33") if k in c.nets}
    facts["arch"] = ch.arch
    c.facts.update(facts)

    order = {"fail": 0, "warn": 1, "info": 2, "pass": 3}
    items = sorted(r.items, key=lambda x: order[x["status"]])
    return {"ok": not any(x["status"] == "fail" for x in items), "checks": items, "facts": facts,
            "counts": {k: sum(x["status"] == k for x in items) for k in ("pass", "info", "warn", "fail")}}
