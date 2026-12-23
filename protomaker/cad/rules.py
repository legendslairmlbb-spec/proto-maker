"""Aturan fabrikasi dan bahan. Semua batas geometri berasal dari sini."""

from __future__ import annotations

from typing import Any

from .. import config
from ..spec.schema import Spec


def rules_for(spec: Spec, tweak: dict[str, Any] | None = None) -> dict[str, Any]:
    """Gabungan aturan metode fabrikasi, printer pengguna, dan koreksi dari putaran verifikasi sebelumnya."""
    st = config.settings()
    if spec.fabrication == "laser_cut":
        lz = st["laser"]
        T = float(lz["thickness"])
        r: dict[str, Any] = {
            "method": "laser_cut", "wall": T, "front": T, "cover": T, "post": 0.0, "clear": 0.2, "divider": T, "duct_gap": 18.0, "wire_gap": 3.0,
            "handle_h": 0.0, "feet_h": 0.0, "bottom_clear": 1.0, "extra_depth": 0.0, "min_depth": 0.0, "radius": 0.0, "bed": [lz["bed"][0], lz["bed"][1], 400],
            "kerf": lz["kerf"], "min_wall": T, "min_bar": max(2.0, T * 0.7), "grille_bar": max(2.4, T * 0.8), "grille_gap": 6.0, "finger": 15.0, "hole_comp": 0.0,
            "lip": 4.5,                                       # panel belakang lebih lebar supaya lubang bautnya tidak menembus tepi
        }
    else:
        pr = st["printer"]
        r = {
            "method": "3d_print", "wall": 2.4, "front": 2.4, "cover": 2.4, "post": 9.0, "clear": float(pr["clearance"]), "divider": 1.6, "duct_gap": 18.0, "wire_gap": 3.0,
            "handle_h": 34.0 if spec.handle else 0.0, "feet_h": 0.0, "bottom_clear": 1.5, "extra_depth": 0.0, "min_depth": 0.0, "radius": float(spec.corner_radius), "bed": list(pr["bed"]),
            "nozzle": pr["nozzle"], "min_wall": round(3 * pr["nozzle"], 2), "min_bar": round(4 * pr["nozzle"], 2), "grille_bar": 2.0, "grille_gap": 6.0, "hole_comp": float(pr["hole_comp"]),
            "max_overhang": 50.0, "max_bridge": 14.0, "lip": 0.0,
        }
        if spec.environment == "outdoor":
            r["wall"] = r["front"] = r["cover"] = 2.8
    r["style"] = spec.grille
    r.update({k: v for k, v in (tweak or {}).items() if k in r or k.startswith("x_")})
    return r


MATERIAL = {
    "PLA": {"density": 1.24, "softens_c": 60, "note": "Mudah dicetak, melunak sekitar 60 °C. Jangan ditinggal di mobil atau di bawah terik matahari."},
    "PETG": {"density": 1.27, "softens_c": 80, "note": "Lebih tahan panas dan lentur, melunak sekitar 80 °C. Cocok untuk luar ruangan."},
    "akrilik": {"density": 1.18, "softens_c": 90, "note": "Kaku dan bening, mudah retak bila sekrup terlalu kencang."},
}
