"""Segitiga untuk render dan viewer: tesselasi per muka, tulis GLB dan STL."""

from __future__ import annotations

import json
import struct
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np


@dataclass
class Mesh:
    v: np.ndarray                      # (n,3) float32
    n: np.ndarray                      # (n,3) float32
    f: np.ndarray                      # (m,3) int32
    color: str = "#cccccc"

    @property
    def triangles(self) -> np.ndarray:
        return self.v[self.f]


@dataclass
class Piece:
    """Satu benda di dalam rakitan: bagian cetak atau komponen."""
    name: str
    label: str
    kind: str                          # printed | component | external
    meshes: list[Mesh] = field(default_factory=list)
    explode: tuple[float, float, float] = (0, 0, 0)
    extra: dict = field(default_factory=dict)

    def bounds(self) -> tuple[np.ndarray, np.ndarray]:
        pts = np.concatenate([m.v for m in self.meshes])
        return pts.min(0), pts.max(0)


def tessellate(shape, color: str, tol: float = 0.12, ang: float = 0.35) -> Mesh:
    """Titik tidak dibagi antar-muka B-rep, jadi silinder halus sementara tepi tetap tajam."""
    vs, ns, fs, base = [], [], [], 0
    for face in shape.faces():
        verts, tris = face.tessellate(tol, ang)
        if not tris:
            continue
        v = np.array([(p.X, p.Y, p.Z) for p in verts], np.float64)
        f = np.array(tris, np.int64)
        fn = np.cross(v[f[:, 1]] - v[f[:, 0]], v[f[:, 2]] - v[f[:, 0]])
        n = np.zeros_like(v)
        for k in range(3):
            np.add.at(n, f[:, k], fn)
        length = np.linalg.norm(n, axis=1, keepdims=True)
        n = n / np.where(length > 1e-12, length, 1)
        vs.append(v)
        ns.append(n)
        fs.append(f + base)
        base += len(v)
    if not vs:
        return Mesh(np.zeros((0, 3), np.float32), np.zeros((0, 3), np.float32), np.zeros((0, 3), np.int32), color)
    return Mesh(np.concatenate(vs).astype(np.float32), np.concatenate(ns).astype(np.float32), np.concatenate(fs).astype(np.int32), color)


def hex_rgb(h: str) -> tuple[float, float, float]:
    h = h.lstrip("#")
    return tuple(int(h[i:i + 2], 16) / 255 for i in (0, 2, 4))  # type: ignore[return-value]


def _linear(c: float) -> float:
    return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4


ROUGH = {"#b9bdc1": (0.35, 0.9), "#c9a24a": (0.35, 0.9), "#16233f": (0.2, 0.1), "#10151b": (0.12, 0.0)}


def write_glb(path: Path, pieces: list[Piece]) -> None:
    """GLB minimal: satu node per benda, satu primitive per warna, satuan mm, sumbu Z ke atas diputar ke Y."""
    blob = bytearray()
    views, accessors, meshes, nodes, materials, mat_index = [], [], [], [], [], {}

    def view(data: bytes, target: int) -> int:
        while len(blob) % 4:
            blob.append(0)
        views.append({"buffer": 0, "byteOffset": len(blob), "byteLength": len(data), "target": target})
        blob.extend(data)
        return len(views) - 1

    for p in pieces:
        prims = []
        grouped: dict[str, list[Mesh]] = {}
        for m in p.meshes:
            if len(m.f):
                grouped.setdefault(m.color, []).append(m)
        for color, group in grouped.items():
            offset, V, N, F = 0, [], [], []
            for m in group:
                V.append(m.v), N.append(m.n), F.append(m.f + offset)
                offset += len(m.v)
            v, n, f = np.concatenate(V), np.concatenate(N), np.concatenate(F)
            v = np.stack([v[:, 0], v[:, 2], -v[:, 1]], 1).astype("<f4")
            n = np.stack([n[:, 0], n[:, 2], -n[:, 1]], 1).astype("<f4")
            if color not in mat_index:
                rough, metal = ROUGH.get(color, (0.72, 0.0))
                mat_index[color] = len(materials)
                materials.append({"name": color, "doubleSided": True, "pbrMetallicRoughness": {"baseColorFactor": [*(_linear(c) for c in hex_rgb(color)), 1], "metallicFactor": metal, "roughnessFactor": rough}})
            a_v = len(accessors)
            accessors.append({"bufferView": view(v.tobytes(), 34962), "componentType": 5126, "count": len(v), "type": "VEC3", "min": v.min(0).tolist(), "max": v.max(0).tolist()})
            accessors.append({"bufferView": view(n.tobytes(), 34962), "componentType": 5126, "count": len(n), "type": "VEC3"})
            accessors.append({"bufferView": view(f.astype("<u4").tobytes(), 34963), "componentType": 5125, "count": int(f.size), "type": "SCALAR"})
            prims.append({"attributes": {"POSITION": a_v, "NORMAL": a_v + 1}, "indices": a_v + 2, "material": mat_index[color]})
        if not prims:
            continue
        ex = p.explode
        meshes.append({"primitives": prims, "name": p.name})
        nodes.append({"mesh": len(meshes) - 1, "name": p.name, "extras": {"label": p.label, "kind": p.kind, "explode": [ex[0], ex[2], -ex[1]], **p.extra}})

    doc = {
        "asset": {"version": "2.0", "generator": "Proto Maker"}, "scene": 0, "scenes": [{"nodes": list(range(len(nodes)))}], "nodes": nodes, "meshes": meshes,
        "materials": materials, "accessors": accessors, "bufferViews": views, "buffers": [{"byteLength": len(blob)}],
    }
    js = json.dumps(doc, separators=(",", ":"), ensure_ascii=False).encode()
    js += b" " * (-len(js) % 4)
    while len(blob) % 4:
        blob.append(0)
    total = 12 + 8 + len(js) + 8 + len(blob)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(struct.pack("<III", 0x46546C67, 2, total) + struct.pack("<II", len(js), 0x4E4F534A) + js + struct.pack("<II", len(blob), 0x004E4942) + bytes(blob))


def write_stl(path: Path, mesh: Mesh) -> None:
    t = mesh.triangles.astype("<f4")
    n = np.cross(t[:, 1] - t[:, 0], t[:, 2] - t[:, 0])
    n /= np.maximum(np.linalg.norm(n, axis=1, keepdims=True), 1e-12)
    rec = np.zeros(len(t), dtype=[("n", "<f4", 3), ("v", "<f4", (3, 3)), ("a", "<u2")])
    rec["n"], rec["v"] = n, t
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"Proto Maker".ljust(80, b" ") + struct.pack("<I", len(t)) + rec.tobytes())
