"""Menyusun rangkaian secara deterministik dari spesifikasi dan komponen terpilih.

Pola daya yang didukung (semuanya DC tegangan rendah):

  battery  : [panel surya -> dioda] + USB-C -> charger -> baterai 1S -> saklar -> [step-up] -> beban
  usb      : port USB-C 5 V -> [saklar] -> beban, step-up bila ada beban 12 V
  mcu_usb  : seluruh alat ditenagai lewat port USB papan mikrokontroler (beban kecil)
  adaptor  : adaptor 12 V -> soket DC -> saklar -> beban, step-down 5 V bila perlu
"""

from __future__ import annotations

from dataclasses import dataclass, field

from ..registry import registry
from ..spec.schema import Spec
from .graph import Circuit

V_BAT = (3.0, 4.2)
V_BAT_LOW = 3.3       # tegangan sel saat hampir habis dan sedang dibebani
V_BAT_TYP = 3.7
FUSE_FROM = 4         # sejak sekian sel paralel, korslet sebelum papan proteksi bisa menghanguskan kabel


@dataclass
class Choice:
    """Satu kombinasi komponen yang dicoba perencana."""
    arch: str
    fan: str | None = None
    mcu: str | None = None
    solar: str | None = None
    charger: str = "charger-tp4056-c"
    cells: int = 1
    cell: str = "cell-18650-2600"
    boost: str = "boost-mt3608"
    boost5: str = "boost-mt3608"
    diode: str = "diode-1n5819"
    display: str = "display-oled-096"
    speakers: int = 2
    swaps: dict[str, str] = field(default_factory=dict)   # slot -> komponen pilihan pengguna
    avoid: list[str] = field(default_factory=list)        # komponen yang habis atau tidak diinginkan

    @property
    def holder(self) -> str:
        return {1: "holder-18650-1", 2: "holder-18650-2p", 4: "holder-18650-4p"}[self.cells]


SENSORS = {
    "temp_humidity": ("sensor-dht22", "Sensor suhu"), "temp_probe": ("sensor-ds18b20", "Probe suhu"), "motion": ("sensor-pir-sr501", "Sensor gerak"),
    "distance": ("sensor-hcsr04", "Sensor jarak"), "soil_moisture": ("sensor-soil-cap", "Sensor tanah"), "gas": ("sensor-mq135", "Sensor udara"),
    "light_level": ("sensor-bh1750", "Sensor cahaya"),
}


def replacement(cid: str, avoid: list[str]) -> str | None:
    """Komponen sekelas yang termurah. Kecocokannya tetap diuji validator, bukan dijamin di sini."""
    old = registry.get(cid)
    if old["class"] in ("gas", "cell_holder"):                # fungsinya berbeda walau sekelas
        return None
    same = [c for c in registry.by_class(old["class"]) if c["id"] not in avoid and (not old["elec"].get("protection") or c["elec"].get("protection"))]
    return min(same, key=lambda c: c["price"]["idr"])["id"] if same else None


class Builder:
    def __init__(self, spec: Spec, ch: Choice) -> None:
        self.spec, self.ch = spec, ch
        self.c = Circuit()
        self.count: dict[str, int] = {}
        self.rails: dict[str, tuple[float, float]] = {}
        self.gpio: list[str] = []
        self.adc: list[str] = []
        self.i2c: list[str] = []
        self.mcu_ref: str | None = None
        self.late: list[tuple[str, str]] = []   # pin yang menunggu rel 5 V dibuat

    # ---------- alat bantu ----------
    def ref(self, prefix: str) -> str:
        self.count[prefix] = self.count.get(prefix, 0) + 1
        return f"{prefix}{self.count[prefix]}"

    def cid(self, slot: str, default: str) -> str:
        pick = self.ch.swaps.get(slot, default)
        return replacement(pick, self.ch.avoid) or pick if pick in self.ch.avoid else pick

    def pin(self, ref: str, kind: str, index: int = 0) -> tuple[str, str]:
        found = [p["name"] for p in self.c.nodes[ref].comp["pins"] if p["kind"] == kind]
        return (ref, found[index])

    def gnd(self):
        return self.c.net("GND", "GND", "ground", "ground", (0, 0))

    def rail(self, rid: str, v: tuple[float, float]):
        self.rails[rid] = v
        name = {"VSW": "Baterai (setelah saklar)", "V5": "5 V", "V12": "12 V"}[rid]
        return self.c.net(rid, name, "power", "power_hi" if rid == "V12" else "power_lo", v)

    def rail_for(self, elec: dict) -> str:
        """Beban yang sanggup hidup langsung dari sel tidak perlu lewat step-up."""
        if self.ch.arch == "battery" and elec["v_min"] <= 3.5 and elec["v_max"] >= 4.2 and elec["v_nom"] <= 4.2 and elec["i_max"] > 0.2:
            return "VSW"
        return "V12" if elec["v_nom"] > 6 else "V5"

    # ---------- penyusunan ----------
    def build(self) -> Circuit:
        spec, ch, c = self.spec, self.ch, self.c
        loads: list[tuple[str, str]] = []          # (ref, rail) yang disambung langsung ke rel daya
        driven: list[tuple[str, str, str]] = []    # (ref, rail, slot) yang disaklar mikrokontroler

        if spec.has("airflow"):
            r = self.ref("M")
            c.add(r, self.cid("fan", ch.fan or "fan-120x25-12v"), "fan", "Kipas")
            rail = self.rail_for(c.nodes[r].elec)
            (driven if ch.mcu else loads).append((r, rail, "fan") if ch.mcu else (r, rail))
        if spec.has("light"):
            r = self.ref("LED")
            c.add(r, self.cid("light", "led-strip-5v-50"), "light", "LED strip")
            rail = self.rail_for(c.nodes[r].elec)
            (driven if ch.mcu else loads).append((r, rail, "light") if ch.mcu else (r, rail))
        if spec.has("pump"):
            r = self.ref("M")
            c.add(r, self.cid("pump", "pump-mini-5v"), "pump", "Pompa")
            rail = "V5"
            (driven if ch.mcu else loads).append((r, rail, "pump") if ch.mcu else (r, rail))
        if spec.has("sound"):
            r = self.ref("U")
            c.add(r, self.cid("amp", "amp-bt-ct14"), "amp", "Ampli Bluetooth")
            loads.append((r, self.rail_for(c.nodes[r].elec)))
            for i in range(ch.speakers):
                s = self.ref("LS")
                c.add(s, self.cid("speaker", "speaker-40mm"), "speaker", f"Speaker {'kiri' if i == 0 else 'kanan'}" if ch.speakers == 2 else "Speaker")
                for sign in ("+", "−"):
                    kind = "spk+" if sign == "+" else "spk-"
                    c.net(f"SPK{i}{sign}", f"Speaker {i + 1}{sign}", "audio", "audio").join(self.pin(r, kind, i), self.pin(s, kind))

        if ch.mcu:
            self._mcu(loads, driven)

        self._power(loads, driven)
        self._ground(loads, driven)
        return c

    # ---------- mikrokontroler, sensor, keluaran ----------
    def _mcu(self, loads: list, driven: list) -> None:
        spec, c = self.spec, self.c
        u = self.ref("U")
        self.mcu_ref = u
        node = c.add(u, self.cid("mcu", self.ch.mcu), "mcu", "Mikrokontroler")
        e = node.elec
        self.gpio, self.adc, self.i2c = list(e["gpio"]), list(e["adc"]), list(e["i2c"])
        loads.append((u, "V5"))
        logic, tol = e["v_logic"], e["v_in_tol"]
        v33 = [p["name"] for p in node.comp["pins"] if p["kind"] == "ref"]

        def supply(ref: str) -> None:
            """Sensor yang sanggup 3,3 V diberi 3,3 V supaya sinyalnya langsung cocok dengan logika 3,3 V."""
            el = c.nodes[ref].elec
            if v33 and logic < 4 and el["v_min"] <= 3.3:
                c.net("V33", "3,3 V (dari papan)", "power", "logic", (3.3, 3.3)).join((u, v33[0]), self.pin(ref, "pwr"))
                self.gnd().join(self.pin(ref, "gnd"))
            else:
                loads.append((ref, "V5"))

        def signal(ref: str, sig: dict) -> None:
            need, name = sig["need"], sig["name"]
            if need == "i2c":
                for kind, pin, color in (("sda", self.i2c[0], "sda"), ("scl", self.i2c[1], "scl")):
                    c.net(kind.upper(), f"I2C {kind.upper()}", "signal", color, (0, logic)).join((u, pin), self.pin(ref, kind))
                c.pin_map.append({"device": c.nodes[ref].label, "signal": f"I2C {sig.get('addr', '')}".strip(), "pin": f"{self.i2c[0]} (SDA), {self.i2c[1]} (SCL)"})
                return
            pool = self.adc if need == "adc" else self.gpio
            if not pool:
                raise ValueError("Pin mikrokontroler tidak cukup")
            pin = pool.pop(0)
            dev_pin = (ref, name) if any(p["name"] == name for p in c.nodes[ref].comp["pins"]) else self.pin(ref, "sig")
            nid = f"{ref}_{name}".replace("+", "P")
            high = sig.get("v_high")
            if need in ("din", "adc") and high and high > tol:
                # Pembagi tegangan 1k/2k menurunkan 5 V menjadi 3,3 V.
                r1, r2 = self.ref("R"), self.ref("R")
                c.add(r1, "res-1k", "divider", "Resistor 1 kΩ")
                c.add(r2, "res-2k", "divider", "Resistor 2 kΩ")
                c.net(nid + "_5V", f"{name} 5 V", "signal", "signal", (0, high)).join(dev_pin, (r1, "1"))
                c.net(nid, f"{name} (dibagi 3,3 V)", "signal", "signal", (0, round(high * 2 / 3, 2))).join((r1, "2"), (r2, "1"), (u, pin))
                self.gnd().join((r2, "2"))
            else:
                c.net(nid, f"{name} {c.nodes[ref].label.lower()}", "signal", "signal", (0, high or logic)).join((u, pin), dev_pin)
            c.pin_map.append({"device": c.nodes[ref].label, "signal": name, "pin": pin})

        for kind, (cid, label) in SENSORS.items():
            if not spec.has(kind):
                continue
            if kind == "gas" and spec.fn("gas").params.get("target") == "combustible":
                cid = "sensor-mq2"
            r = self.ref("X")
            c.add(r, self.cid(kind, cid), kind, label)
            supply(r)
            for sig in c.nodes[r].elec["signals"]:
                signal(r, sig)
            if kind == "temp_probe":
                rp = self.ref("R")
                c.add(rp, "res-4k7", "pullup", "Resistor 4,7 kΩ")
                c.nets[f"{r}_DATA"].join((rp, "1"))
                supply_net = c.net_of(*self.pin(r, "pwr"))
                if supply_net:
                    supply_net.join((rp, "2"))
                else:
                    self.late.append((rp, "2"))
        if spec.has("display"):
            r = self.ref("DS")
            c.add(r, self.cid("display", self.ch.display), "display", "Layar")
            supply(r)
            signal(r, c.nodes[r].elec["signals"][0])
        if spec.has("alarm"):
            r = self.ref("BZ")
            c.add(r, self.cid("alarm", "buzzer-5v"), "alarm", "Buzzer")
            signal(r, {"name": "+", "need": "dout"})
            self.gnd().join(self.pin(r, "gnd"))
        if spec.has("servo"):
            r = self.ref("M")
            c.add(r, self.cid("servo", "servo-sg90"), "servo", "Servo")
            loads.append((r, "V5"))
            signal(r, c.nodes[r].elec["signals"][0])
        if spec.has("relay"):
            r = self.ref("K")
            c.add(r, self.cid("relay", "relay-1ch-5v"), "relay", "Relay")
            loads.append((r, "V5"))
            signal(r, c.nodes[r].elec["signals"][0])
        if spec.has("button"):
            r = self.ref("S")
            c.add(r, self.cid("button", "button-12mm"), "button", "Tombol")
            signal(r, c.nodes[r].elec["signals"][0])
            self.gnd().join(self.pin(r, "gnd"))

        # Beban besar disaklar lewat modul MOSFET, bukan langsung dari pin.
        for ref, rail, slot in driven:
            q = self.ref("Q")
            c.add(q, self.cid("driver", "mosfet-d4184"), "driver", f"MOSFET {c.nodes[ref].label.lower()}")
            pin = self.gpio.pop(0) if self.gpio else None
            if pin is None:
                raise ValueError("Pin mikrokontroler tidak cukup")
            c.net(f"{q}_TRIG", f"Kendali {c.nodes[ref].label.lower()}", "signal", "signal", (0, logic)).join((u, pin), (q, "TRIG/PWM"))
            c.net(f"{q}_OUT", f"{c.nodes[ref].label} +", "power", "power_hi", None).join((q, "OUT+"), self.pin(ref, "pwr"))
            c.net(f"{q}_RET", f"{c.nodes[ref].label} −", "ground", "bat-", None).join((q, "OUT−"), self.pin(ref, "gnd"))
            c.pin_map.append({"device": c.nodes[ref].label, "signal": "nyala/mati", "pin": pin})
            if c.nodes[ref].elec.get("inductive"):
                d = self.ref("D")
                c.add(d, "diode-1n5819", "flyback", "Dioda pengaman")
                c.nets[f"{q}_OUT"].join((d, "K (garis)"))
                c.nets[f"{q}_RET"].join((d, "A (anoda)"))

    # ---------- sumber dan konversi daya ----------
    def _power(self, loads: list, driven: list) -> None:
        spec, ch, c = self.spec, self.ch, self.c
        need = {rail for _, rail in loads} | {rail for _, rail, _ in driven}
        gnd = self.gnd()

        def attach(rid: str, v: tuple[float, float]):
            n = self.rail(rid, v)
            for ref, rail in loads:
                if rail == rid:
                    n.join(self.pin(ref, "pwr"))
            if rid == "V5":
                n.join(*self.late)
            for i, (ref, rail, _) in enumerate(driven):
                if rail == rid:
                    q = [k for k in c.nodes if k.startswith("Q")][i]
                    n.join((q, "VIN+"))
                    c.nets[f"{q}_OUT"].v = v
            return n

        def converter(slot: str, cid: str, source_net, rid: str, volts: float, label: str) -> None:
            u = self.ref("U")
            c.add(u, self.cid(slot, cid), slot, label, set_v=volts)
            source_net.join(self.pin(u, "in+"))
            gnd.join(self.pin(u, "in-"), self.pin(u, "out-"))
            attach(rid, (volts, volts)).join(self.pin(u, "out+"))

        if ch.arch == "battery":
            u = self.ref("U")
            c.add(u, self.cid("charger", ch.charger), "charger", "Charger")
            bt = self.ref("BT")
            c.add(bt, ch.holder, "holder", f"Baterai {ch.cells}×18650", note=f"{ch.cells} sel paralel" if ch.cells > 1 else "1 sel")
            if ch.cells >= FUSE_FROM:
                f = self.ref("F")
                c.add(f, self.cid("fuse", "fuse-inline-5a"), "fuse", "Sekring baterai")
                c.net("BATP", "Baterai + (sebelum sekring)", "power", "bat+", V_BAT).join(self.pin(bt, "pwr"), (f, "1"))
                c.net("BATF", "Baterai +", "power", "bat+", V_BAT).join((f, "2"), self.pin(u, "bat+"))
            else:
                c.net("BATP", "Baterai +", "power", "bat+", V_BAT).join(self.pin(bt, "pwr"), self.pin(u, "bat+"))
            c.net("BATN", "Baterai −", "ground", "bat-", (0, 0)).join(self.pin(bt, "gnd"), self.pin(u, "bat-"))
            if ch.solar:
                pv, j, d = self.ref("PV"), self.ref("J"), self.ref("D")
                c.add(pv, self.cid("solar", ch.solar), "solar", "Panel surya")
                panel = c.nodes[pv].comp
                v = (0, panel["elec"]["v_oc"])
                c.add(d, self.cid("diode", ch.diode), "diode", "Dioda panel")
                if panel["mount"]["type"] == "external":
                    c.add(j, self.cid("solar_jack", "jack-dc-022k"), "solar_jack", "Soket panel")
                    c.net("PVP", "Panel +", "power", "solar", v).join(self.pin(pv, "pwr"), self.pin(j, "pwr"), (d, "A (anoda)"))
                    c.net("GNDIN", "Masukan −", "ground", "ground", (0, 0)).join(self.pin(pv, "gnd"), self.pin(j, "gnd"), self.pin(u, "in-"))
                else:
                    self.count["J"] = 0
                    c.net("PVP", "Panel +", "power", "solar", v).join(self.pin(pv, "pwr"), (d, "A (anoda)"))
                    c.net("GNDIN", "Masukan −", "ground", "ground", (0, 0)).join(self.pin(pv, "gnd"), self.pin(u, "in-"))
                c.net("VIN", "Masukan cas", "power", "solar", (0, panel["elec"]["v_oc"])).join((d, "K (garis)"), self.pin(u, "in+"))
            s = self.ref("S")
            c.add(s, self.cid("switch", "switch-kcd1"), "switch", "Saklar utama")
            c.net("VBAT", "Keluaran charger +", "power", "power_hi", V_BAT).join(self.pin(u, "out+"), (s, "1"))
            gnd.join(self.pin(u, "out-"))
            vsw = attach("VSW", V_BAT).join((s, "2"))
            if "V5" in need:
                converter("boost5", ch.boost5, vsw, "V5", 5.0, "Step-up 5 V")
            if "V12" in need:
                converter("boost", ch.boost, vsw, "V12", 12.0, "Step-up 12 V")

        elif ch.arch == "mcu_usb":
            attach("V5", (4.7, 5.2))
            c.facts["usb_via_mcu"] = True

        elif ch.arch == "usb":
            j = self.ref("J")
            c.add(j, self.cid("usb_port", "usb-c-breakout"), "usb_port", "Port USB-C")
            src = c.net("VBUS", "USB 5 V", "power", "power_hi", (4.75, 5.25)).join(self.pin(j, "pwr"))
            gnd.join(self.pin(j, "gnd"))
            if not ch.mcu:
                s = self.ref("S")
                c.add(s, self.cid("switch", "switch-kcd1"), "switch", "Saklar utama")
                src.join((s, "1"))
                v5 = attach("V5", (4.75, 5.25)).join((s, "2"))
            else:
                v5 = attach("V5", (4.75, 5.25))
                for p in src.pins:
                    v5.join(p)
                del c.nets["VBUS"]
            if "V12" in need:
                converter("boost", ch.boost, v5, "V12", 12.0, "Step-up 12 V")

        elif ch.arch == "adaptor":
            ps, j, s = self.ref("PS"), self.ref("J"), self.ref("S")
            c.add(ps, self.cid("adaptor", "adaptor-12v-2a"), "adaptor", "Adaptor 12 V")
            c.add(j, self.cid("power_jack", "jack-dc-022k"), "power_jack", "Soket daya")
            c.add(s, self.cid("switch", "switch-kcd1"), "switch", "Saklar utama")
            c.net("VADP", "Adaptor +", "power", "power_hi", (11.4, 12.6)).join(self.pin(ps, "pwr"), self.pin(j, "pwr"), (s, "1"))
            gnd.join(self.pin(ps, "gnd"), self.pin(j, "gnd"))
            v12 = attach("V12", (11.4, 12.6)).join((s, "2"))
            if "V5" in need:
                converter("buck", "buck-lm2596", v12, "V5", 5.0, "Step-down 5 V")
        else:
            raise ValueError(f"Arsitektur daya tidak dikenal: {ch.arch}")

    def _ground(self, loads: list, driven: list) -> None:
        g, c = self.gnd(), self.c
        for ref, _ in loads:
            g.join(self.pin(ref, "gnd"))
        for ref in c.nodes:
            if ref.startswith("Q"):
                g.join((ref, "VIN−"), (ref, "GND"))


def build(spec: Spec, ch: Choice) -> Circuit:
    return Builder(spec, ch).build()
