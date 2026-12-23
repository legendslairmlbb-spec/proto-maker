"""Representasi rangkaian: node (komponen) dan net (sambungan) yang bisa diperiksa mesin."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from ..registry import registry

WIRE_COLOR = {
    "power_hi": "#c8372d", "power_lo": "#e07b1f", "solar": "#c79a00", "ground": "#23272a", "bat+": "#c8372d", "bat-": "#5b6166",
    "logic": "#8a5a2b", "signal": "#2f6fd0", "sda": "#2f6fd0", "scl": "#7a57c2", "audio": "#1f8a5b",
}


@dataclass
class Node:
    ref: str
    component_id: str
    slot: str
    label: str
    set_v: float | None = None
    note: str = ""

    @property
    def comp(self) -> dict:
        return registry.get(self.component_id)

    @property
    def elec(self) -> dict:
        return self.comp["elec"]


@dataclass
class Net:
    id: str
    name: str
    kind: str                                   # power | ground | signal | audio
    pins: list[tuple[str, str]] = field(default_factory=list)
    v: tuple[float, float] | None = None        # rentang tegangan terhadap ground net terkait
    color: str = WIRE_COLOR["signal"]
    i_typ: float = 0.0
    i_max: float = 0.0
    note: str = ""

    def join(self, *pins: tuple[str, str]) -> "Net":
        for p in pins:
            if p not in self.pins:
                self.pins.append(p)
        return self


@dataclass
class Circuit:
    nodes: dict[str, Node] = field(default_factory=dict)
    nets: dict[str, Net] = field(default_factory=dict)
    facts: dict[str, Any] = field(default_factory=dict)
    pin_map: list[dict[str, str]] = field(default_factory=list)

    def add(self, ref: str, component_id: str, slot: str, label: str | None = None, **kw: Any) -> Node:
        n = Node(ref, component_id, slot, label or registry.get(component_id)["short"], **kw)
        self.nodes[ref] = n
        return n

    def net(self, nid: str, name: str, kind: str, color: str, v: tuple[float, float] | None = None) -> Net:
        if nid not in self.nets:
            self.nets[nid] = Net(nid, name, kind, v=v, color=WIRE_COLOR[color])
        return self.nets[nid]

    def net_of(self, ref: str, pin: str) -> Net | None:
        return next((n for n in self.nets.values() if (ref, pin) in n.pins), None)

    def as_dict(self) -> dict[str, Any]:
        return {
            "nodes": [
                {"ref": n.ref, "component_id": n.component_id, "slot": n.slot, "label": n.label, "name": n.comp["name"], "set_v": n.set_v, "note": n.note,
                 "pins": [p["name"] for p in n.comp["pins"]]} for n in self.nodes.values()
            ],
            "nets": [
                {"id": n.id, "name": n.name, "kind": n.kind, "pins": [list(p) for p in n.pins], "v": list(n.v) if n.v else None, "color": n.color,
                 "i_typ": round(n.i_typ, 3), "i_max": round(n.i_max, 3), "note": n.note} for n in self.nets.values()
            ],
            "facts": self.facts, "pin_map": self.pin_map,
        }


def from_dict(d: dict[str, Any]) -> Circuit:
    c = Circuit(facts=d.get("facts", {}), pin_map=d.get("pin_map", []))
    for n in d["nodes"]:
        c.nodes[n["ref"]] = Node(n["ref"], n["component_id"], n["slot"], n["label"], n.get("set_v"), n.get("note", ""))
    for n in d["nets"]:
        c.nets[n["id"]] = Net(n["id"], n["name"], n["kind"], [tuple(p) for p in n["pins"]], tuple(n["v"]) if n["v"] else None, n["color"], n["i_typ"], n["i_max"], n.get("note", ""))
    return c
