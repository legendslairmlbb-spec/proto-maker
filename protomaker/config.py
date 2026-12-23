"""Lokasi berkas dan pengaturan yang bisa diubah pengguna.

Semua data yang dihasilkan saat aplikasi berjalan (proyek, database, pengaturan)
berada di `proyek/`, sehingga kode dan data tidak tercampur di git.
"""

from __future__ import annotations

import copy
import json
import os
import threading
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
REGISTRY_DIR = ROOT / "registry" / "components"
WEB_DIST = ROOT / "web" / "dist"
EXTENSION_DIR = ROOT / "extension"



def _read_env(path: Path) -> None:
    """Isi variabel lingkungan dari berkas .env (KUNCI=nilai). Variabel yang sudah ada tidak ditimpa."""
    if not path.is_file():
        return
    for line in path.read_text(encoding="utf-8-sig").splitlines():
        key, eq, value = line.partition("=")
        key = key.strip()
        if eq and key and not key.startswith("#"):
            os.environ.setdefault(key, value.strip().strip("\"'"))


if "PYTEST_VERSION" not in os.environ:
    _read_env(ROOT / ".env")

DATA_DIR = Path(os.environ.get("PROTOMAKER_DATA") or ROOT / "proyek").resolve()
DB_PATH = DATA_DIR / "proto-maker.db"
SETTINGS_PATH = DATA_DIR / "pengaturan.json"
OVERRIDES_PATH = DATA_DIR / "registry-ukuran-saya.json"

HOST = os.environ.get("PROTOMAKER_HOST") or "127.0.0.1"
PORT = int(os.environ.get("PROTOMAKER_PORT") or 8787)

DEFAULTS: dict[str, Any] = {
    "printer": {
        "bed": [220, 220, 250],
        "nozzle": 0.4,
        "material": "PETG",
        "clearance": 0.25,
        "hole_comp": 0.2,
    },
    "laser": {"bed": [600, 400], "thickness": 3.0, "kerf": 0.15},
    "cost": {"shipping_per_store": 12000, "print_waste": 1.1},
    "market": {
        "cache_hours": 24,
        "auto_refresh": True,
        "delay_s": 5,
        "max_results": 20,
        "affiliate": {"tokopedia": "", "shopee": ""},
    },
    "apify": {"keys": "", "max_results": 12, "others": ["lazada", "blibli", "aliexpress"]},
    "energy": {"sun_hours": 4.5},
    "llm": {
        "provider": "none",
        "base_url": "",
        "model": "",
        "api_key": "",
        "vision": True,
    },
    # Model yang melihat gambar. `llm` berarti memakai LLM di atas.
    "vision": {"provider": "llm", "base_url": "", "model": "", "api_key": ""},
}

_lock = threading.Lock()


def _merge(base: dict, extra: dict) -> dict:
    out = copy.deepcopy(base)                                 # nilai bawaan tidak boleh ikut berubah saat hasilnya diubah
    for k, v in extra.items():
        out[k] = _merge(base[k], v) if isinstance(v, dict) and isinstance(base.get(k), dict) else v
    return out


def ensure_dirs() -> None:
    DATA_DIR.mkdir(parents=True, exist_ok=True)


def settings() -> dict[str, Any]:
    try:
        stored = json.loads(SETTINGS_PATH.read_text(encoding="utf-8"))
    except (FileNotFoundError, json.JSONDecodeError):
        stored = {}
    merged = _merge(DEFAULTS, stored)
    # Variabel lingkungan menang, supaya kunci API tidak wajib disimpan ke berkas.
    for part in ("llm", "vision"):
        env = {k: os.environ.get(f"{part.upper()}_{k.upper()}") for k in ("provider", "base_url", "model", "api_key")}
        merged[part].update({k: v for k, v in env.items() if v})
    if os.environ.get("APIFY_KEYS"):
        merged["apify"]["keys"] = os.environ["APIFY_KEYS"]
    return merged


def save_settings(patch: dict[str, Any]) -> dict[str, Any]:
    ensure_dirs()
    with _lock:
        try:
            stored = json.loads(SETTINGS_PATH.read_text(encoding="utf-8"))
        except (FileNotFoundError, json.JSONDecodeError):
            stored = {}
        stored = _merge(stored, patch)
        write_json(SETTINGS_PATH, stored)
    return settings()


def write_json(path: Path, data: Any) -> None:
    """Tulis lewat berkas sementara, supaya berkas lama tidak rusak kalau proses terputus."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(tmp, path)


def read_json(path: Path, default: Any = None) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (FileNotFoundError, json.JSONDecodeError):
        return default
