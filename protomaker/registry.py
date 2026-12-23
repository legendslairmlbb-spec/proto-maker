"""Canonical Component Registry: satu-satunya sumber dimensi dan spesifikasi listrik.

Isi pabrik ada di `registry/components/*.json`. Hasil ukur pengguna disimpan
terpisah sebagai timpaan, jadi pembaruan registry tidak menghapus ukuran mereka.
"""

from __future__ import annotations

import copy
import json
import threading
from typing import Any, Iterable

from . import config

SOURCE_LABEL = {
    "measured": "Hasil ukur Anda",
    "listing": "Halaman penjual, sudah Anda setujui",
    "datasheet": "Datasheet",
    "standard": "Standar industri",
    "market": "Halaman penjual",
    "common": "Umum untuk modul klon",
    "unverified": "Belum terverifikasi",
}
# Sumber yang boleh dipakai langsung tanpa mengukur barangnya dulu.
TRUSTED = {"measured", "datasheet", "standard"}
KEYS = ("w", "h", "d", "hole")                               # `hole`: diameter ulir komponen yang dipasang dengan mur
FAN_PITCH = {25: 20, 30: 24, 40: 32, 50: 40, 60: 50, 70: 60, 80: 71.5, 92: 82.5, 120: 105, 140: 124.5}


class Registry:
    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._base: dict[str, dict] = {}
        self._items: dict[str, dict] = {}
        self.reload()

    # ---------- memuat ----------
    def reload(self) -> None:
        with self._lock:
            base: dict[str, dict] = {}
            for path in sorted(config.REGISTRY_DIR.glob("*.json")):
                for item in json.loads(path.read_text(encoding="utf-8")):
                    if item["id"] in base:
                        raise ValueError(f"ID ganda di registry: {item['id']} ({path.name})")
                    item["group"] = path.stem
                    base[item["id"]] = item
            self._base = base
            self._apply_overrides()

    def _apply_overrides(self) -> None:
        over = config.read_json(config.OVERRIDES_PATH, {}) or {}
        items = copy.deepcopy(self._base)
        for cid, custom in (over.get("added") or {}).items():
            items[cid] = {**copy.deepcopy(custom), "group": "custom", "custom": True}
        for cid, dims in (over.get("dims") or {}).items():
            if cid in items:
                items[cid] = resize(items[cid], {k: dims[k] for k in KEYS if k in dims})
                items[cid]["dims_source"] = dims.get("source", "measured")
                if dims.get("ref"):
                    items[cid]["dims_ref"] = dims["ref"]
        self._items = items

    # ---------- membaca ----------
    def get(self, cid: str) -> dict:
        try:
            return self._items[cid]
        except KeyError:
            raise KeyError(f"Komponen tidak ada di registry: {cid}") from None

    def has(self, cid: str) -> bool:
        return cid in self._items

    def all(self) -> list[dict]:
        return list(self._items.values())

    def by_class(self, *classes: str) -> list[dict]:
        return [c for c in self._items.values() if c["class"] in classes]

    def ids(self) -> Iterable[str]:
        return self._items.keys()

    def original_dims(self, cid: str) -> dict | None:
        base = self._base.get(cid)
        return dict(base["dims"]) if base else None

    # ---------- mengubah ----------
    def set_measured(self, cid: str, dims: dict[str, float], *, source: str = "measured", ref: str = "") -> dict:
        """Simpan hasil ukur, atau ukuran penjual yang disetujui pengguna (`source="listing"`). Kosong berarti kembali ke bawaan."""
        self.get(cid)
        with self._lock:
            over = config.read_json(config.OVERRIDES_PATH, {}) or {}
            table = over.setdefault("dims", {})
            clean = {k: round(float(v), 2) for k, v in dims.items() if k in KEYS and v}
            for k, v in clean.items():
                if not 0.3 <= v <= 2000:
                    raise ValueError(f"Ukuran {k} = {v} mm tidak masuk akal")
            if clean:
                table[cid] = {**clean, "source": source, "ref": ref[:200]}
            else:
                table.pop(cid, None)
            config.write_json(config.OVERRIDES_PATH, over)
            self._apply_overrides()
        return self.get(cid)

    def add(self, item: dict[str, Any]) -> dict:
        """Tambah komponen buatan pengguna (kotak pembatas sederhana sudah cukup)."""
        item = normalise(item)
        with self._lock:
            if item["id"] in self._base:
                raise ValueError(f"ID {item['id']} sudah dipakai registry bawaan")
            over = config.read_json(config.OVERRIDES_PATH, {}) or {}
            over.setdefault("added", {})[item["id"]] = item
            config.write_json(config.OVERRIDES_PATH, over)
            self._apply_overrides()
        return self.get(item["id"])

    def clone(self, base_id: str, name: str, dims: dict[str, float], price: int = 0, keyword: str = "") -> dict:
        """Komponen baru yang mirip komponen lama: sifat listrik dan cara pasangnya disalin, ukurannya diganti."""
        base = self.get(base_id)
        name = " ".join(name.split())
        if not 3 <= len(name) <= 90:
            raise ValueError("Nama komponen harus 3 sampai 90 huruf")
        clean = {k: round(float(dims.get(k) or base["dims"][k]), 2) for k in ("w", "h", "d")} | {k: round(float(v), 2) for k, v in dims.items() if k == "hole" and v}
        if any(not 0.3 <= v <= 2000 for v in clean.values()):
            raise ValueError("Ukuran harus antara 0,3 dan 2000 mm")
        item = resize(base, clean)
        words = [w for w in "".join(ch if ch.isalnum() else " " for ch in (keyword or name).lower()).split() if len(w) > 1][:3]
        cid = "".join(ch if ch.isalnum() else "-" for ch in name.lower()).strip("-")
        while "--" in cid:
            cid = cid.replace("--", "-")
        item.update(id=f"saya-{cid[:50]}", name=name, short=name[:32], keywords=[keyword or name.lower()], dims_ref=f"Diukur sendiri, disalin dari {base['name']}", measure=[],
                    price={"idr": int(price) or base["price"]["idr"], "basis": "estimate"}, match={**item["match"], "name": [[w] for w in words] or item["match"]["name"]})
        item.pop("group", None)
        if self.has(item["id"]):
            raise ValueError("Komponen dengan nama itu sudah ada")
        return self.add(item)

    def remove_custom(self, cid: str) -> None:
        with self._lock:
            over = config.read_json(config.OVERRIDES_PATH, {}) or {}
            if cid not in (over.get("added") or {}):
                raise ValueError("Hanya komponen buatan sendiri yang bisa dihapus")
            del over["added"][cid]
            (over.get("dims") or {}).pop(cid, None)
            config.write_json(config.OVERRIDES_PATH, over)
            self._apply_overrides()


def measures(c: dict) -> list[dict[str, Any]]:
    """Ukuran yang menentukan pas tidaknya komponen di casing.

    `over` dan `under` adalah kelebihan dan kekurangan (mm) yang masih muat tanpa
    mengubah gambar, sesuai kelonggaran di penata letak. `soft` berarti selisihnya
    perlu dilihat tetapi tidak langsung membuat barangnya salah.
    """
    m, d = c["mount"], c["dims"]
    one = lambda key, label, mm, over, under, soft=False: {"key": key, "label": label, "mm": mm, "over": over, "under": under, "soft": soft}      # noqa: E731
    kind, ring = m["type"], m.get("fix") == "ring"
    if kind == "fan":
        return [one("w", "Sisi rangka", d["w"], 0.6, 1.2), one("d", "Tebal", d["d"], 1.0, 2.0)]
    if kind == "nut":
        return [one("hole", "Diameter ulir", m["thread"], 0.4, 1.0)]
    if kind == "in_holder":
        return [one("w", "Panjang", d["w"], 1.0, 1.0), one("h", "Diameter", d["h"], 0.4, 0.8)]
    if ring:
        return [one("w", "Diameter", d["w"], 0.3, 1.0), one("d", "Tinggi", d["d"], 1.5, 99.0, True)]
    if kind == "snap":
        return [one("w", "Panjang bingkai", d["w"], 1.5, 1.0), one("h", "Lebar bingkai", d["h"], 1.5, 1.0)]
    if kind == "flange":
        return [one("w", "Panjang badan", d["w"], 0.5, 1.0), one("h", "Lebar badan", d["h"], 0.5, 1.0)]
    if kind == "surface":
        return [one("w", "Panjang", d["w"], 0.6, 2.0), one("h", "Lebar", d["h"], 0.6, 2.0)]
    if kind in ("board", "holder", "window"):
        return [one("w", "Panjang", d["w"], 0.5, 1.5), one("h", "Lebar", d["h"], 0.5, 1.5), one("d", "Tinggi", d["d"], 1.5, 99.0, True)]
    return []


def sizes_of(c: dict) -> dict[str, float]:
    """Ukuran penting sebagai {kunci: mm}, untuk mengetahui apakah gambar lama masih memakai ukuran yang sama."""
    return {m["key"]: m["mm"] for m in measures(c)}


def size_text(c: dict, values: dict[str, float] | None = None) -> str:
    """Ukuran penting untuk dibaca manusia: 36 × 17 × 14, atau 65 × Ø18,4 untuk yang bulat."""
    v = sizes_of(c) if values is None else values
    return " × ".join(("Ø" if m["label"].startswith("Diameter") else "") + f"{v[m['key']]:g}".replace(".", ",") for m in measures(c) if m["key"] in v)


def resize(item: dict, dims: dict[str, float]) -> dict:
    """Terapkan ukuran baru ke semua yang digambar: tapak, lubang di dinding, letak baut, dan bentuk 3D."""
    out = copy.deepcopy(item)
    old, m = item["dims"], out["mount"]
    kind, ring = m["type"], m.get("fix") == "ring"
    new = {**old, **{k: float(v) for k, v in dims.items() if k in old}}
    if (kind == "fan" or ring) and "w" in dims:
        new["h"] = new["w"]                                   # persegi atau bulat: satu ukuran untuk dua sisi
    if kind == "in_holder" and "h" in dims:
        new["d"] = new["h"]
    fu, fv, fn = (new[k] / old[k] if old.get(k) else 1.0 for k in ("w", "h", "d"))
    du, dv = new["w"] - old["w"], new["h"] - old["h"]
    r = lambda v: round(v, 2)                                 # noqa: E731
    out["dims"], out["dims_source"] = new, "measured"

    if pcb := m.get("pcb"):
        pcb.update(w=r(pcb["w"] * fu), h=r(pcb["h"] * fv), t=r(pcb["t"] * fn) if ring else pcb["t"])
    if "depth_in" in m:
        m["depth_in"] = r(m["depth_in"] * fn)
    for w in m.get("windows", []):
        w.update(u=r(w["u"] * fu), v=r(w["v"] * fv))
        if ring:
            w["d"] = r(w["d"] * fu)
    if ring:
        m["ring_d"] = r(m["ring_d"] + du)
    if kind == "window" and "holes" in m:                     # jarak lubang baut ke tepi papan tetap
        m["holes"].update(pu=r(m["holes"]["pu"] + du), pv=r(m["holes"]["pv"] + dv))
    if kind in ("snap", "flange"):
        cut, lip = m["cut"], m["bezel" if kind == "snap" else "flange"]
        cut.update(w=r(cut["w"] + du), h=r(cut["h"] + dv))
        lip.update(w=r(lip["w"] + du), h=r(lip["h"] + dv))
        if "by_t" in cut:
            cut["by_t"] = [[t, r(v + du)] for t, v in cut["by_t"]]
        if kind == "flange":
            m["holes"]["pitch"] = r(m["holes"]["pitch"] + du)
    if kind == "light":
        m["window"].update(w=r(m["window"]["w"] + du), h=r(m["window"]["h"] + dv))
    screw = 1.0
    if kind == "nut" and "hole" in dims:
        screw, grow = float(dims["hole"]) / m["thread"], float(dims["hole"]) - m["thread"]
        m.update(thread=float(dims["hole"]), hole=r(m["hole"] + grow), keep_d=r(m["keep_d"] + max(0.0, grow)))
    if kind == "fan":
        size = min(FAN_PITCH, key=lambda k: abs(k - new["w"]))
        if abs(du) > 1.5:                                     # rangka ukuran lain, bukan sekadar toleransi pabrik
            m["holes"]["pitch"] = FAN_PITCH[size] if abs(size - new["w"]) <= 3 else r(m["holes"]["pitch"] * fu)
        m.update(bore=r(m["bore"] * fu), hub=r(m["hub"] * min(1.0, fu)))

    for s in out["shape"]:
        k = s["k"]
        if k in ("box", "tray", "dots"):
            s["size"] = [r(s["size"][0] * fu), r(s["size"][1] * fv), r(s["size"][2] * fn)]
        if "at" in s:
            s["at"] = [r(s["at"][0] * fu), r(s["at"][1] * fv), r(s["at"][2] * fn)]
        if k in ("cyl", "cone", "ring") and (ring or screw != 1.0):
            s.update({q: r(s[q] * (fu if ring else screw)) for q in ("d", "d2") if q in s}, h=r(s["h"] * fn))
        if k == "cyl" and kind == "in_holder":
            s.update(d=r(s["d"] * fv), h=r(s["h"] * fu))
        if k == "fan":
            s.update(size=new["w"], depth=new["d"], bore=r(s["bore"] * fu), hub=r(s["hub"] * min(1.0, fu)), pitch=m["holes"]["pitch"])
    return out


def normalise(item: dict[str, Any]) -> dict:
    """Lengkapi komponen buatan pengguna dengan nilai bawaan yang aman."""
    need = [k for k in ("id", "class", "name") if not item.get(k)]
    if need:
        raise ValueError("Kolom wajib belum diisi: " + ", ".join(need))
    dims = item.get("dims") or {}
    if not all(dims.get(k) for k in ("w", "h", "d")):
        raise ValueError("Dimensi panjang, lebar, dan tinggi wajib diisi")
    out = {
        "short": item["name"],
        "keywords": [item["name"].lower()],
        "dims_source": "measured",
        "dims_ref": "Diisi manual",
        "measure": [],
        "mass_g": 10,
        "price": {"idr": 0, "basis": "estimate"},
        "spec": {},
        "match": {"name": [[w] for w in item["name"].lower().split()[:2]], "attrs": {}, "reject": [], "prefer": []},
        "elec": {"type": "none"},
        "pins": [],
        "mount": {"type": "board", "lift": 2.5, "pcb_t": 1.6},
        "shape": [{"k": "box", "at": [0, 0, 0], "size": [dims["w"], dims["h"], dims["d"]], "col": "pcb_blue"}],
    }
    out.update(copy.deepcopy(item))
    out["id"] = "".join(ch if ch.isalnum() else "-" for ch in str(out["id"]).lower()).strip("-")
    return out


registry = Registry()
