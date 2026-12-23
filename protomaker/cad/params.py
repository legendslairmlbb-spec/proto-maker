"""Menerjemahkan tata letak menjadi file parameter untuk kode topologi.

Kode topologi hanya membaca angka-angka ini. Ketika komponen diganti, file
parameter dihitung ulang dan kode topologinya tetap sama.
"""

from __future__ import annotations

from typing import Any

from ..registry import registry
from ..spec.schema import Spec
from .layout import BRACKET, foot_rows

USB_OPENING = {"usb_c": (12.6, 7.0, 3.0), "usb_micro": (12.0, 8.0, 2.0)}


def make(spec: Spec, layout: dict[str, Any], r: dict[str, Any]) -> dict[str, Any]:
    W, D, H = layout["W"], layout["D"], layout["H"]
    t, tf, tc = r["wall"], r["front"], r["cover"]
    Wo, Ho, Do = round(W + 2 * t, 2), round(H + 2 * t, 2), round(D + tf + tc, 2)
    X = lambda x: round(x - W / 2, 3)      # noqa: E731  rongga -> dunia
    Y = lambda y: round(y + tf, 3)         # noqa: E731
    Z = lambda z: round(z + t, 3)          # noqa: E731
    comp = r["hole_comp"]

    P: dict[str, Any] = {
        "meta": {"name": spec.name, "method": r["method"], "material": spec.material if r["method"] == "3d_print" else "akrilik", "finger": r.get("finger", 0)},
        "box": {"Wo": Wo, "Ho": Ho, "Do": Do, "W": W, "H": H, "D": D, "t": t, "tf": tf, "tc": tc, "r": min(r["radius"], (min(Wo, Ho) / 2) - 1), "post": r["post"], "clear": r["clear"], "chamfer": 1.2, "lip": r["lip"]},
        "screw": {"pilot": 2.5 + comp * 0.5, "hole": 3.2 + comp, "depth": 12.0},
        "grille": {"style": r["style"], "bar": r["grille_bar"], "gap": r["grille_gap"], "spokes": 6, "fine": round(r["min_wall"] if r["method"] == "3d_print" else r["min_bar"] + 0.1, 2)},
        "duct": None, "handle": None, "feet": None, "vents": [], "keyholes": [],
        "front": [], "cover": [], "right": [], "left": [], "top": [], "bottom": [],
        "components": [],
    }
    if layout["duct"]:
        P["duct"] = {"z": Z(layout["duct"]["z"]), "t": r["divider"], "notch": [12.0, 7.0]}
    if r["handle_h"]:
        P["handle"] = {"h": r["handle_h"], "depth": min(20.0, round(Do * 0.42, 1)), "slot_h": round(r["handle_h"] - 12.0, 1), "slot_w": round(min(Wo - 40.0, 96.0), 1)}
    if r["feet_h"]:
        ext = r.get("x_feet_ext", 16.0)
        P["feet"] = {"h": r["feet_h"], "w": 16.0, "ext": ext, "x": round(Wo / 2 - 17.0, 2), "y": [Y(v) for v in foot_rows(D)], "hole": 3.2 + comp, "head_d": 6.4, "head_h": 3.0}

    for ref, p in layout["placed"].items():
        it = layout["items"][ref]
        c = registry.get(it.cid)
        m = c["mount"]
        face, a, b, rot = p["face"], p["a"], p["b"], p["rot"]
        wall = {"front": tf, "back": tc}.get(face, t)
        at = {"front": [X(a), Z(b)], "back": [X(a), Z(b)], "cover": [X(a), Z(b)], "right": [Y(a), Z(b)], "left": [Y(a), Z(b)], "top": [X(a), Y(b)], "bottom": [X(a), Y(b)]}[face]
        target = P["cover"] if face in ("cover", "back") else P[face]
        rec: dict[str, Any] = {"ref": ref, "cid": it.cid, "kind": it.kind, "face": face, "at": at, "rot": rot}

        if it.kind == "fan":
            hole = {"op": "holes", "at": at, "pitch": m["holes"]["pitch"], "d": m["holes"]["d"], "for": ref}
            grille = {"op": "cut", "shape": "grille", "at": at, "d": m["bore"], "hub": m["hub"], "for": ref}
            P["front"] += [grille, hole]
            P["cover"].append({**grille, "intake": True})
        elif it.kind == "light":
            w = m["window"]
            P["front"].append({"op": "thin", "shape": "rect", "at": at, "w": w["w"], "h": w["h"], "r": w["r"], "leave": m["diffuser"], "for": ref})
        elif it.kind == "snap":
            cw = next((v for lim, v in m["cut"]["by_t"] if wall <= lim), m["cut"]["w"])
            target.append({"op": "cut", "shape": "rect", "at": at, "w": cw, "h": m["cut"]["h"], "r": 0.4, "for": ref})
        elif it.kind == "nut":
            target.append({"op": "cut", "shape": "circle", "at": at, "d": round(m["hole"] + comp * 0.5, 2), "for": ref})
        elif it.kind == "flange":
            target.append({"op": "cut", "shape": "rect", "at": at, "w": m["cut"]["w"], "h": m["cut"]["h"], "r": 0.5, "for": ref, "slot": True})
            for s in (-1, 1):
                target.append({"op": "cut", "shape": "circle", "at": [round(at[0] + s * m["holes"]["pitch"] / 2, 3), at[1]], "d": m["holes"]["d"] if r["method"] == "laser_cut" else round(1.6 + comp * 0.5, 2), "for": ref, "ear": s, "reach": round(m["holes"]["pitch"] / 2 - m["cut"]["w"] / 2 + 0.2, 2)})
        elif it.kind == "window":
            flip = -1 if face in ("left",) else 1
            for w in m["windows"]:
                q = [round(at[0] + flip * w["u"], 3), round(at[1] + w["v"], 3)]
                f = {"op": "cut", "at": q, "for": ref}
                if w["shape"] == "rect":
                    f.update(shape="rect", w=w["w"], h=w["h"], r=w.get("r", 1.0))
                elif w["shape"] == "circle":
                    f.update(shape="circle", d=w["tube"] + 0.6 if w.get("tube") and r["method"] == "laser_cut" else w["d"])      # tanpa penahan sudut, tabung sensornya yang mengepas di lubang
                elif w["shape"] == "slots":
                    f.update(shape="slots", w=w["w"], h=w["h"])
                else:
                    f.update(shape="grille", d=w["d"], hub=0, fine=True)
                target.append(f)
            if m["fix"] == "corners":
                target.append({"op": "corners", "at": at, "w": m["pcb"]["w"], "h": m["pcb"]["h"], "lift": m["gap"], "rise": round(m["gap"] + min(m["pcb"]["t"], 6) + 1.4, 2), "open": None, "for": ref})
            elif m["fix"] == "ring":
                target.append({"op": "ring", "at": at, "d": m["ring_d"], "rise": round(min(6.0, m["pcb"]["t"] * 0.5), 2), "for": ref})
            else:
                target.append({"op": "posts", "at": at, "pu": m["holes"]["pu"], "pv": m["holes"]["pv"], "rise": m["gap"], "d": m["holes"]["post"], "pilot": round(m["holes"]["pilot"] + comp * 0.5, 2), "hole": m["holes"]["d"], "for": ref})
        elif it.kind == "surface":
            rec["recess"] = m["recess"] if r["method"] == "3d_print" else 0.0        # lembaran laser tidak bisa dibuat cekung
            if rec["recess"]:
                target.append({"op": "recess", "shape": "rect", "at": at, "w": c["dims"]["w"] + 0.6, "h": c["dims"]["h"] + 0.6, "r": 1.0, "deep": m["recess"], "for": ref})
            target.append({"op": "cut", "shape": "circle", "at": at, "d": 6.0, "for": ref})
        elif it.kind in ("board", "holder"):
            turned = rot in (90, 270)
            w, h = (c["dims"]["h"], c["dims"]["w"]) if turned else (c["dims"]["w"], c["dims"]["h"])
            lift = m.get("lift", 0.0)
            open_side = {"right": "right", "left": "left"}.get(p.get("port_face"))
            rise = lift + (m.get("pcb_t", 1.6) + 1.4 if it.kind == "board" else m["wall"])
            P["cover"].append({"op": "corners", "at": at, "w": w, "h": h, "lift": lift, "rise": round(rise, 2), "open": open_side, "for": ref})
            if it.kind == "holder":
                span = 20.0 if not turned else 0.0
                for s in (-1, 1):
                    for e in (-1, 1):
                        q = [round(at[0] + s * 20.0, 3), round(at[1] + e * (h / 2 + 2.6), 3)] if not turned else [round(at[0] + e * (w / 2 + 2.6), 3), round(at[1] + s * 20.0, 3)]
                        P["cover"].append({"op": "cut", "shape": "rect", "at": q, "w": 5.0 if span else 2.2, "h": 2.2 if span else 5.0, "r": 0.4, "for": ref, "tie": True})
            if it.hot:
                P["vents"].append({"at": at, "w": round(min(w - 9, 26), 1), "h": round(min(h - 7.5, 12), 1), "for": ref})
            if it.port:
                pw, ph, pr = USB_OPENING[m["port"]["type"]]
                depth = lift + m["pcb_t"] + m["port"]["n"]
                side = P[p["port_face"]]
                side.append({"op": "cut", "shape": "rect", "at": [round(Do - tc - depth, 3), at[1]], "w": ph, "h": pw, "r": min(pr, ph / 2 - 0.05), "for": ref, "port": m["port"]["type"]})
            rec["lift"] = lift
        P["components"].append(rec)

    if spec.pose == "wall":
        z = Z(layout["hang"])
        off = round(min(Wo / 2 - 24, 30.0), 2) if Wo > 70 else 0.0
        P["keyholes"] = [{"at": [-off, z]}, {"at": [off, z]}] if off else [{"at": [0.0, z]}]
    return P


__all__ = ["BRACKET", "make"]
