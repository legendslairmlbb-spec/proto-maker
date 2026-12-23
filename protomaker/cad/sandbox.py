"""Menjalankan kode desain yang diubah (oleh pengguna atau LLM) di proses terpisah.

Tiga lapis pagar: pemeriksaan sintaks (hanya build123d dan math), builtins
terbatas, dan proses anak dengan batas waktu serta lingkungan kosong. Ini pagar
untuk mencegah kecelakaan, bukan penjara untuk kode yang sengaja jahat; jangan
menempelkan kode dari sumber yang tidak dipercaya.
"""

from __future__ import annotations

import ast
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any

TIMEOUT = 120
ALLOWED = {"build123d", "math", "__future__"}
BANNED = {"open", "exec", "eval", "compile", "globals", "locals", "vars", "getattr", "setattr", "delattr", "input", "breakpoint", "memoryview", "help", "exit", "quit", "Mesher", "ExportSVG", "ExportDXF"}
# Modul sistem yang bisa terjangkau lewat atribut pustaka lain, misalnya build123d.<sesuatu>.os
BANNED |= {"os", "sys", "subprocess", "shutil", "pathlib", "Path", "io", "builtins", "importlib", "socket", "ctypes", "tempfile", "inspect", "logging", "urllib", "requests", "pickle"}
BANNED_PREFIX = ("import_", "export_")


class CodeError(ValueError):
    """Kode desain ditolak atau gagal dijalankan. Pesannya aman ditampilkan dan dikirim balik ke LLM."""


def check(code: str) -> None:
    try:
        tree = ast.parse(code)
    except SyntaxError as e:
        raise CodeError(f"Sintaks salah di baris {e.lineno}: {e.msg}") from None
    has_build = False
    for node in ast.walk(tree):
        line = getattr(node, "lineno", 0)
        if isinstance(node, ast.Import):
            for a in node.names:
                if a.name.split(".")[0] not in ALLOWED or a.name != a.name.split(".")[0]:
                    raise CodeError(f"Baris {line}: import “{a.name}” tidak diizinkan. Hanya build123d dan math.")
        elif isinstance(node, ast.ImportFrom):
            if node.level or node.module not in ALLOWED:
                raise CodeError(f"Baris {line}: import dari “{node.module}” tidak diizinkan. Hanya build123d dan math.")
            for a in node.names:
                if a.name in BANNED or a.name.startswith(BANNED_PREFIX):
                    raise CodeError(f"Baris {line}: “{a.name}” tidak diizinkan karena mengakses berkas.")
        elif isinstance(node, ast.Name):
            if node.id in BANNED or node.id.startswith("__") or node.id.startswith(BANNED_PREFIX):
                raise CodeError(f"Baris {line}: “{node.id}” tidak diizinkan di kode desain.")
        elif isinstance(node, ast.Attribute):
            if node.attr.startswith("__") or node.attr in BANNED or node.attr.startswith(BANNED_PREFIX):
                raise CodeError(f"Baris {line}: atribut “{node.attr}” tidak diizinkan di kode desain.")
        elif isinstance(node, ast.FunctionDef) and node.name == "build":
            has_build = True
    if not has_build:
        raise CodeError("Fungsi build(P) tidak ditemukan")


RUNNER = r'''
import json, sys, traceback, builtins
src, params, out = sys.argv[1:4]
try:
    import resource
    resource.setrlimit(resource.RLIMIT_AS, (6 * 1024**3, 6 * 1024**3))
except Exception:
    pass
import build123d, math
from build123d import Compound, export_brep
from pathlib import Path
real_import = builtins.__import__
def guarded(name, g=None, l=None, fromlist=(), level=0):
    if level or name.split(".")[0] not in ("build123d", "math", "__future__"):
        raise ImportError("import %s tidak diizinkan" % name)
    return real_import(name, g, l, fromlist, level)
names = """abs all any bool dict divmod enumerate filter float format frozenset hash int isinstance issubclass iter len list map max min next object pow print range repr reversed round set slice sorted str
sum super tuple type zip ArithmeticError AssertionError Exception IndexError KeyError RuntimeError StopIteration TypeError ValueError ZeroDivisionError property staticmethod classmethod""".split()
safe = {n: getattr(builtins, n) for n in names}
safe.update(__import__=guarded, __build_class__=builtins.__build_class__, None_=None)
def fail(kind, e):
    tb = [f for f in traceback.extract_tb(e.__traceback__) if f.filename == "desain.py"]
    where = " (baris %d: %s)" % (tb[-1].lineno, code.splitlines()[tb[-1].lineno - 1].strip()[:120]) if tb else ""
    Path(out, "result.json").write_text(json.dumps({"error": "%s: %s%s" % (type(e).__name__, str(e)[:400], where), "kind": kind}))
    sys.exit(0)
code = Path(src).read_text(encoding="utf-8")
P = json.loads(Path(params).read_text(encoding="utf-8"))
env = {"__builtins__": safe, "__name__": "desain"}
try:
    exec(compile(code, "desain.py", "exec"), env)
    parts = env["build"](P)
except BaseException as e:
    fail("run", e)
try:
    if not isinstance(parts, dict) or not parts:
        raise TypeError("build(P) harus mengembalikan dict {nama: Part}")
    names = []
    for i, (name, part) in enumerate(parts.items()):
        solids = part.solids()
        if not solids:
            raise ValueError("bagian %s kosong" % name)
        export_brep(Compound(solids), str(Path(out, "%d.brep" % i)))
        names.append(str(name)[:40])
    Path(out, "result.json").write_text(json.dumps({"names": names}))
except BaseException as e:
    fail("result", e)
'''


def run(code: str, P: dict[str, Any], timeout: int = TIMEOUT) -> dict[str, Any]:
    """Bangun semua bagian dari kode. Hasil sama dengan memanggil build(P) langsung."""
    from build123d import Part, import_brep
    check(code)
    with tempfile.TemporaryDirectory(prefix="pm-") as tmp:
        d = Path(tmp)
        (d / "code.txt").write_text(code, encoding="utf-8")
        (d / "params.json").write_text(json.dumps(P), encoding="utf-8")
        (d / "runner.py").write_text(RUNNER, encoding="utf-8")
        keep = {k: os.environ[k] for k in ("PATH", "SYSTEMROOT", "WINDIR", "TEMP", "TMP", "LD_LIBRARY_PATH", "LOCALAPPDATA", "USERPROFILE", "HOME") if k in os.environ}
        try:
            r = subprocess.run([sys.executable, "-I", "-X", "utf8", str(d / "runner.py"), str(d / "code.txt"), str(d / "params.json"), str(d)], cwd=tmp, env=keep, capture_output=True, text=True, timeout=timeout)
        except subprocess.TimeoutExpired:
            raise CodeError(f"Kode desain berjalan lebih dari {timeout} detik dan dihentikan") from None
        path = d / "result.json"
        if not path.exists():
            raise CodeError("Proses CAD berhenti mendadak. " + (r.stderr or "").strip()[-300:])
        result = json.loads(path.read_text())
        if "error" in result:
            raise CodeError(result["error"])
        out = {}
        for i, name in enumerate(result["names"]):
            shape = import_brep(str(d / f"{i}.brep"))
            out[name] = Part(shape.wrapped) if hasattr(shape, "wrapped") else shape
        return out
