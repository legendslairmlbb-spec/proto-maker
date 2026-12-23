"""Perender perangkat lunak (numpy, tanpa OpenGL) supaya hasilnya sama di semua komputer.

Dipakai untuk: gambar yang diperiksa VLM, ilustrasi langkah rakit, dan sampul proyek.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from pathlib import Path

import numpy as np
from PIL import Image

from .mesh import Piece, hex_rgb

CUT_COLOR = np.array([0.86, 0.36, 0.20], np.float32)
EDGE = np.array([0.13, 0.15, 0.17], np.float32)


@dataclass
class Style:
    color: str | None = None          # timpa warna asli
    alpha: float = 1.0
    hidden: bool = False


def camera(azimuth: float, elevation: float) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Arah pandang ortografik. azimuth 0 = dari depan (-Y), positif = berputar ke kanan benda."""
    a, e = math.radians(azimuth), math.radians(elevation)
    toward = np.array([math.sin(a) * math.cos(e), -math.cos(a) * math.cos(e), math.sin(e)])     # dari benda ke kamera
    right = np.array([math.cos(a), math.sin(a), 0.0])
    up = np.cross(toward, right)
    return right, up, toward


def _raster(tris, norms, cols, part, w, h, project, clip):
    """Z-buffer satu lapis dengan scanline tervektor.

    Tiap segitiga dipecah menjadi baris piksel, lalu tiap baris direntangkan dari
    tepi kiri ke tepi kanan. Kedalaman, normal, dan jarak ke bidang potong linear
    di layar, jadi cukup dihitung lewat gradien.
    """
    n = w * h
    Z = np.full(n, -np.inf, np.float64)
    T = np.full(n, -1, np.int64)                              # segitiga pemenang per piksel
    right, up, toward, scale, center = project
    X = ((tris @ right) - center[0]) * scale + w / 2
    Y = h / 2 - ((tris @ up) - center[1]) * scale
    D = tris @ toward
    det = (X[:, 1] - X[:, 0]) * (Y[:, 2] - Y[:, 0]) - (X[:, 2] - X[:, 0]) * (Y[:, 1] - Y[:, 0])
    good = np.abs(det) > 1e-9
    inv = np.where(good, 1 / np.where(good, det, 1), 0)

    def plane(a):
        """Koefisien (konstanta, d/dx, d/dy) dari nilai di tiga sudut segitiga."""
        d1, d2 = a[:, 1] - a[:, 0], a[:, 2] - a[:, 0]
        gx = (d1 * (Y[:, 2] - Y[:, 0]) - d2 * (Y[:, 1] - Y[:, 0])) * inv
        gy = (d2 * (X[:, 1] - X[:, 0]) - d1 * (X[:, 2] - X[:, 0])) * inv
        return a[:, 0] - gx * X[:, 0] - gy * Y[:, 0], gx, gy

    z0, zx, zy = plane(D)
    if clip is not None:
        c0, cx, cy = plane(tris @ clip[0])
    y0 = np.clip(np.ceil(Y.min(1) - 0.5), 0, h).astype(np.int64)
    y1 = np.clip(np.floor(Y.max(1) - 0.5), -1, h - 1).astype(np.int64)
    rows = np.where(good, np.maximum(y1 - y0 + 1, 0), 0)
    ids = np.nonzero(rows)[0]
    # Potong pekerjaan supaya memori tetap kecil: perkiraan luas = 0,5 |det| + tinggi.
    load = np.cumsum(np.abs(det[ids]) * 0.5 + rows[ids])
    cuts = np.searchsorted(load, np.arange(2.5e6, load[-1], 2.5e6)) if len(ids) else []
    for group in np.split(ids, np.unique(cuts)) if len(ids) else []:
        if not len(group):
            continue
        k = rows[group]
        t = np.repeat(group, k)
        y = y0[t] + (np.arange(len(t)) - np.repeat(np.cumsum(k) - k, k))
        yc = y + 0.5
        lo, hi = np.full(len(t), np.inf), np.full(len(t), -np.inf)
        for i, j in ((0, 1), (1, 2), (2, 0)):
            ya, yb = Y[t, i], Y[t, j]
            on = (yc >= np.minimum(ya, yb)) & (yc < np.maximum(ya, yb))
            x = X[t, i] + (yc - ya) * (X[t, j] - X[t, i]) / np.where(ya == yb, 1, yb - ya)
            lo = np.where(on, np.minimum(lo, x), lo)
            hi = np.where(on, np.maximum(hi, x), hi)
        ok = hi >= lo
        t, y, lo, hi = t[ok], y[ok], lo[ok], hi[ok]
        a = np.clip(np.ceil(lo - 0.5), 0, w).astype(np.int64)
        b = np.clip(np.floor(hi - 0.5), -1, w - 1).astype(np.int64)
        span = np.maximum(b - a + 1, 0)
        r = np.repeat(np.arange(len(t)), span)
        if not len(r):
            continue
        x = a[r] + (np.arange(len(r)) - np.repeat(np.cumsum(span) - span, span))
        t, y = t[r], y[r]
        xc, yc = x + 0.5, y + 0.5
        idx = y * w + x
        z = z0[t] + zx[t] * xc + zy[t] * yc
        if clip is not None:
            keep = c0[t] + cx[t] * xc + cy[t] * yc <= clip[1]
            idx, z, t = idx[keep], z[keep], t[keep]
        near = z > Z[idx]
        idx, z, t = idx[near], z[near], t[near]
        np.maximum.at(Z, idx, z)
        win = z == Z[idx]
        T[idx[win]] = t[win]

    N, C = np.zeros((n, 3), np.float32), np.zeros((n, 3), np.float32)
    P, B = np.full(n, -1, np.int32), np.zeros(n, bool)
    hit = np.nonzero(T >= 0)[0]
    if len(hit):
        t = T[hit]
        xc, yc = hit % w + 0.5, hit // w + 0.5
        for q in range(3):
            n0, nx, ny = plane(norms[:, :, q].astype(np.float64))
            N[hit, q] = n0[t] + nx[t] * xc + ny[t] * yc
        C[hit], P[hit] = cols[t], part[t]
        B[hit] = (np.cross(tris[:, 1] - tris[:, 0], tris[:, 2] - tris[:, 0]) @ toward < 0)[t]
    return Z, N, C, P, B


def _shade(N, C, B, toward, right, up, section):
    n = N / np.maximum(np.linalg.norm(N, axis=1, keepdims=True), 1e-9)
    n = np.where((n @ toward)[:, None] < 0, -n, n)
    key = toward * 0.86 + right * 0.30 + up * 0.42                # cahaya dari sekitar kamera, sedikit ke kanan atas
    key = key / np.linalg.norm(key)
    light = 0.50 + 0.46 * np.clip(n @ key, 0, 1) + 0.09 * np.clip(n[:, 2], 0, 1) - 0.06 * np.clip(-n[:, 2], 0, 1)
    out = np.clip(C * light[:, None], 0, 1)
    if section:
        out[B] = CUT_COLOR
    return out


def _edges(Z, N, P, w, h, px):
    """Garis tepi dari lompatan benda, kedalaman, atau arah permukaan."""
    z, p = Z.reshape(h, w), P.reshape(h, w)
    n = (N / np.maximum(np.linalg.norm(N, axis=1, keepdims=True), 1e-9)).reshape(h, w, 3)
    e = np.zeros((h, w), bool)
    fz = np.where(np.isfinite(z), z, -1e6)
    for ax in (0, 1):
        a, b = [slice(None)] * 2, [slice(None)] * 2
        a[ax], b[ax] = slice(1, None), slice(None, -1)
        a, b = tuple(a), tuple(b)
        d = (p[a] != p[b]) | (np.abs(fz[a] - fz[b]) > px * 9) | ((n[a] * n[b]).sum(-1) < 0.80) & (p[a] >= 0)
        e[a] |= d
    return e.ravel()


def render(pieces: list[Piece], *, azimuth: float = 32, elevation: float = 24, size: tuple[int, int] = (900, 700), styles: dict[str, Style] | None = None,
           explode: float = 0.0, section: tuple[tuple[float, float, float], float] | None = None, background: str | None = "#ffffff", fit: tuple[np.ndarray, np.ndarray] | None = None,
           margin: float = 0.07, supersample: int = 2) -> Image.Image:
    styles = styles or {}
    right, up, toward = camera(azimuth, elevation)
    w, h = size[0] * supersample, size[1] * supersample
    solid, ghost = [], []
    pts = []
    for i, p in enumerate(pieces):
        st = styles.get(p.name, Style())
        if st.hidden:
            continue
        shift = np.array(p.explode, np.float64) * explode
        for m in p.meshes:
            if not len(m.f):
                continue
            v = m.v.astype(np.float64) + shift
            col = np.array(hex_rgb(st.color or m.color), np.float32)
            (ghost if st.alpha < 1 else solid).append((v[m.f], m.n[m.f], np.repeat(col[None], len(m.f), 0), np.full(len(m.f), i, np.int32), st.alpha))
            pts.append(v)
    if not pts:
        return Image.new("RGB", size, background or "#ffffff")
    if fit is not None:
        lo, hi = fit
        corners = np.array([[x, y, z] for x in (lo[0], hi[0]) for y in (lo[1], hi[1]) for z in (lo[2], hi[2])], np.float64)
    else:
        corners = np.concatenate(pts)
    u, v = corners @ right, corners @ up
    center = ((u.min() + u.max()) / 2, (v.min() + v.max()) / 2)
    scale = min(w * (1 - 2 * margin) / max(u.max() - u.min(), 1e-6), h * (1 - 2 * margin) / max(v.max() - v.min(), 1e-6))
    project = (right, up, toward, scale, center)
    clip = (np.array(section[0], np.float64), section[1]) if section else None

    bg = np.array(hex_rgb(background or "#ffffff"), np.float32)
    img = np.repeat(bg[None], w * h, 0)
    alpha = np.zeros(w * h, np.float32)
    depth = np.full(w * h, -np.inf)

    def layer(group):
        return [np.concatenate([g[k] for g in group]) for k in range(4)]

    if solid:
        T, NN, CC, PP = layer(solid)
        Z, N, C, P, B = _raster(T, NN, CC, PP, w, h, project, clip)
        hit = P >= 0
        shaded = _shade(N, C, B, toward, right, up, section is not None)
        edge = _edges(Z, N, P, w, h, supersample / scale)
        shaded[edge & hit] = shaded[edge & hit] * 0.35 + EDGE * 0.65
        img[hit], alpha[hit], depth = shaded[hit], 1.0, Z
    if ghost:
        a = ghost[0][4]
        T, NN, CC, PP = layer(ghost)
        Z, N, C, P, B = _raster(T, NN, CC, PP, w, h, project, clip)
        front = (P >= 0) & (Z > depth)
        shaded = _shade(N, C, B, toward, right, up, False)
        edge = _edges(Z, N, P, w, h, supersample / scale) & front
        img[front] = img[front] * (1 - a) + shaded[front] * a
        img[edge] = img[edge] * 0.55 + EDGE * 0.45
        alpha[front] = np.maximum(alpha[front], a)
    rgb = (np.clip(img, 0, 1).reshape(h, w, 3) * 255 + 0.5).astype(np.uint8)
    if background is None:
        rgba = np.dstack([rgb, (alpha.reshape(h, w) * 255).astype(np.uint8)])
        return Image.fromarray(rgba, "RGBA").resize(size, Image.LANCZOS)
    return Image.fromarray(rgb, "RGB").resize(size, Image.LANCZOS)


def save(img: Image.Image, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    img.save(path)
