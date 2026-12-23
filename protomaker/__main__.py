"""`python -m protomaker`: nyalakan server lokal dan buka situsnya."""

from __future__ import annotations

import socket
import sys
import threading
import webbrowser

from . import config, db, project
from .market import runner, store


def _busy(port: int) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.settimeout(0.4)
        return s.connect_ex((config.HOST, port)) == 0


def main() -> int:
    if sys.version_info < (3, 12):
        print("Proto Maker butuh Python 3.12 atau lebih baru.")
        return 1
    url = f"http://localhost:{config.PORT}"
    if _busy(config.PORT):
        print(f"Port {config.PORT} sedang dipakai. Kalau itu Proto Maker yang sudah menyala, buka {url}")
        print("Kalau bukan, jalankan dengan port lain lewat variabel PROTOMAKER_PORT.")
        return 1
    db.connect()
    added = store.seed_if_empty()
    if added:
        print(f"{added} listing Tokopedia bawaan dimuat.")
    store.upgrade()
    project.recover()
    runner.recover()
    print(f"Proto Maker menyala di {url}")
    print("Tutup jendela ini atau tekan Ctrl+C untuk mematikan.")
    if "--diam" not in sys.argv:
        threading.Timer(1.2, webbrowser.open, (url,)).start()
    import uvicorn
    uvicorn.run("protomaker.api:app", host=config.HOST, port=config.PORT, log_level="warning")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
