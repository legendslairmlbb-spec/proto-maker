"""Perkakas baris perintah: `python -m protomaker.tools <perintah>`.

  step <id> <berkas.step>   tulis bentuk 3D sederhana satu komponen
  gambar                    buat ulang gambar kecil, kartu rujukan, dan STEP semua komponen registry
  cocokkan                  hitung ulang pencocokan semua listing dengan registry
"""

from __future__ import annotations

import sys
from pathlib import Path

from . import config
from .registry import measures, registry

IMAGE_DIR = config.ROOT / "registry" / "gambar"
CARD_DIR = config.ROOT / "registry" / "rujukan"
STEP_DIR = config.ROOT / "registry" / "step"


def _piece(cid: str):
    from .cad.mesh import Piece, tessellate
    from .cad.shapes import PALETTE, component_parts
    parts = component_parts(cid, 2.4, True)
    return Piece(cid, registry.get(cid)["name"], "component", [tessellate(p, PALETTE.get(col, col), 0.1, 0.3) for p, col, _ in parts]) if parts else None


def thumbnail(cid: str, path: Path) -> bool:
    from .cad.render import render, save
    piece = _piece(cid)
    if piece is None:
        return False
    save(render([piece], azimuth=-28, elevation=38, size=(240, 240), background=None, margin=0.08), path)
    return True


def card(cid: str, path: Path) -> bool:
    """Kartu rujukan untuk dibandingkan dengan foto produk: tampak miring, tampak atas, dan tampak samping."""
    from PIL import Image, ImageDraw, ImageFont

    from .cad.render import render
    piece = _piece(cid)
    if piece is None or not measures(registry.get(cid)):
        return False
    im = Image.new("RGB", (880, 500), "white")
    im.paste(render([piece], azimuth=-28, elevation=38, size=(520, 480), background="#ffffff", margin=0.1), (10, 10))
    im.paste(render([piece], azimuth=0, elevation=90, size=(330, 230), background="#ffffff", margin=0.08), (540, 30))
    im.paste(render([piece], azimuth=0, elevation=0, size=(330, 200), background="#ffffff", margin=0.08), (540, 290))
    d = ImageDraw.Draw(im)
    for y, label in ((8, "Tampak atas"), (268, "Tampak samping")):
        d.text((540, y), label, fill="#5b6167", font=ImageFont.load_default(16))
    path.parent.mkdir(parents=True, exist_ok=True)
    im.quantize(128).save(path)
    return True


def main() -> int:
    if len(sys.argv) < 2:
        print(__doc__)
        return 1
    cmd = sys.argv[1]
    if cmd == "step":
        from .cad.export import component_step
        component_step(sys.argv[2], Path(sys.argv[3]))
    elif cmd == "gambar":
        from .cad.export import component_step
        n = 0
        for c in registry.all():
            if not c["shape"] or c.get("custom"):
                continue
            thumbnail(c["id"], IMAGE_DIR / f"{c['id']}.png")
            card(c["id"], CARD_DIR / f"{c['id']}.png")
            component_step(c["id"], STEP_DIR / f"{c['id']}.step")
            n += 1
        print(f"{n} komponen selesai")
    elif cmd == "cocokkan":
        from .market import store
        print(f"{store.rematch_all()} listing dicocokkan ulang")
    else:
        print(__doc__)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
