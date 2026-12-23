"""Daftar potong kabel: tiap sambungan net dipecah menjadi kabel titik-ke-titik dengan panjang dan ukuran."""

from __future__ import annotations

import math
from typing import Any

from ..circuit.graph import Circuit

COLOR_NAME = {"#c8372d": "merah", "#e07b1f": "oranye", "#c79a00": "kuning", "#8a5a2b": "cokelat", "#23272a": "hitam", "#5b6166": "abu-abu", "#2f6fd0": "biru", "#7a57c2": "ungu", "#1f8a5b": "hijau"}
# Kabel yang biasanya sudah terpasang dari pabrik (mm).
BUILT_IN = {"dc_fan": 250, "cell_holder": 140, "pump": 180, "servo": 240, "temp_probe": 1000, "solar": 0, "adaptor": 1000}
OFFSET = {"in+": (-1, 1), "in-": (-1, -1), "out+": (1, 1), "out-": (1, -1), "bat+": (0, 1), "bat-": (0, -1)}


def _spot(ref: str, pin: str, circuit: Circuit, centers: dict[str, tuple[float, float, float]]) -> tuple[float, float, float] | None:
    c = centers.get(ref)
    if c is None:
        return None
    d = circuit.nodes[ref].comp["dims"]
    kind = next((p["kind"] for p in circuit.nodes[ref].comp["pins"] if p["name"] == pin), "")
    u, v = OFFSET.get(kind, (0, 0))
    return c[0] + u * d["w"] * 0.4, c[1], c[2] + v * d["h"] * 0.35


def wire_list(circuit: Circuit, centers: dict[str, tuple[float, float, float]] | None = None) -> list[dict[str, Any]]:
    """`centers`: posisi 3D komponen dari hasil CAD. Tanpa itu panjang diisi perkiraan 150 mm."""
    centers = centers or {}
    out: list[dict[str, Any]] = []
    order = {"ground": 0, "power": 1, "signal": 2, "audio": 3}
    for n in sorted(circuit.nets.values(), key=lambda n: order.get(n.kind, 9)):
        pins = list(n.pins)
        if len(pins) < 2:
            continue
        # Benda di luar casing hanya bertemu rangkaian lewat soketnya, jadi kabelnya tidak ikut disolder di dalam.
        slot = lambda r: circuit.nodes[r].slot                       # noqa: E731
        jack = next((q for q in pins if slot(q[0]) in ("solar_jack", "power_jack")), None)
        outer = next((q for q in pins if slot(q[0]) in ("solar", "adaptor")), None) if jack else None
        if outer:
            pins.remove(outer)
            if slot(outer[0]) == "solar":
                out.append({"id": f"W{len(out) + 1}", "net": n.id, "net_name": n.name, "from": list(outer), "to": list(jack), "from_label": circuit.nodes[outer[0]].label, "to_label": "Pigtail DC jantan",
                            "color": n.color, "color_name": COLOR_NAME.get(n.color, "bebas"), "awg": 22, "length_mm": 0, "v": list(n.v) if n.v else None, "i_max": round(n.i_max, 2), "built_in": outer[0],
                            "note": "sambung kabel panel ke pigtail, lalu colok ke soket"})
            if len(pins) < 2:
                continue
        spots = [_spot(r, p, circuit, centers) for r, p in pins]

        def dist(i: int, j: int) -> float:
            a, b = spots[i], spots[j]
            return 110.0 if a is None or b is None else sum(abs(x - y) for x, y in zip(a, b))

        # Pohon rentang minimum: kabel terpendek yang menyatukan semua pin.
        joined, rest = [0], list(range(1, len(pins)))
        while rest:
            i, j = min(((i, j) for i in joined for j in rest), key=lambda q: dist(*q) - (30 if pins[q[0]][0] == pins[q[1]][0] else 0))
            rest.remove(j)
            joined.append(j)
            length = max(40, math.ceil((dist(i, j) * 1.15 + 35) / 10) * 10)
            a, b = pins[i], pins[j]
            lead = next((r for r, _ in (a, b) if circuit.nodes[r].comp["class"] in BUILT_IN and BUILT_IN[circuit.nodes[r].comp["class"]]), None)
            heavy = n.kind != "signal" and (n.i_max >= 0.45 or n.kind == "ground" and n.i_max >= 0.45)
            out.append({
                "id": f"W{len(out) + 1}", "net": n.id, "net_name": n.name, "from": list(a), "to": list(b), "from_label": circuit.nodes[a[0]].label, "to_label": circuit.nodes[b[0]].label,
                "color": n.color, "color_name": COLOR_NAME.get(n.color, "bebas"), "awg": 22 if heavy else 26, "length_mm": length, "v": list(n.v) if n.v else None, "i_max": round(n.i_max, 2),
                "built_in": lead, "note": f"pakai kabel bawaan {circuit.nodes[lead].label.lower()}" if lead else "",
            })
    return out


def metres(wires: list[dict[str, Any]]) -> dict[int, float]:
    """Kebutuhan kabel per ukuran, dalam meter, dengan cadangan 20% untuk salah potong."""
    total: dict[int, float] = {}
    for w in wires:
        if not w["built_in"]:
            total[w["awg"]] = total.get(w["awg"], 0.0) + w["length_mm"] / 1000 * 1.2
    return total
