"""SQLite tipis: listing toko, riwayat harga, antrean pengecekan, dan indeks proyek."""

from __future__ import annotations

import json
import sqlite3
import threading
import time
from contextlib import contextmanager
from typing import Any, Iterator

from . import config

SCHEMA = """
CREATE TABLE IF NOT EXISTS listings (
  id INTEGER PRIMARY KEY,
  marketplace TEXT NOT NULL,
  url TEXT NOT NULL UNIQUE,
  title TEXT NOT NULL,
  price INTEGER,
  price_before INTEGER,
  stock INTEGER,
  rating REAL,
  sold INTEGER,
  shop TEXT,
  city TEXT,
  badge TEXT,
  image TEXT,
  preorder INTEGER DEFAULT 0,
  min_order INTEGER DEFAULT 1,
  weight_g INTEGER,
  description TEXT,
  variants TEXT,
  keyword TEXT,
  first_seen REAL NOT NULL,
  last_checked REAL NOT NULL,
  detail_checked REAL,
  gone INTEGER DEFAULT 0
);
CREATE INDEX IF NOT EXISTS ix_listings_keyword ON listings(keyword);

CREATE TABLE IF NOT EXISTS matches (
  listing_id INTEGER NOT NULL REFERENCES listings(id) ON DELETE CASCADE,
  component_id TEXT NOT NULL,
  confidence REAL NOT NULL,
  status TEXT NOT NULL,
  method TEXT NOT NULL DEFAULT 'rule',
  detail TEXT NOT NULL,
  updated REAL NOT NULL,
  PRIMARY KEY (listing_id, component_id)
);
CREATE INDEX IF NOT EXISTS ix_matches_component ON matches(component_id, status);

CREATE TABLE IF NOT EXISTS price_history (
  listing_id INTEGER NOT NULL REFERENCES listings(id) ON DELETE CASCADE,
  at REAL NOT NULL,
  price INTEGER,
  stock INTEGER
);
CREATE INDEX IF NOT EXISTS ix_history ON price_history(listing_id, at);

CREATE TABLE IF NOT EXISTS jobs (
  id INTEGER PRIMARY KEY,
  kind TEXT NOT NULL,              -- search | shop | product
  marketplace TEXT NOT NULL,
  query TEXT NOT NULL,             -- kata kunci atau URL produk
  component_id TEXT,
  status TEXT NOT NULL,            -- queued | running | done | failed | blocked
  priority INTEGER DEFAULT 0,
  created REAL NOT NULL,
  started REAL,
  finished REAL,
  found INTEGER,
  error TEXT
);
CREATE INDEX IF NOT EXISTS ix_jobs ON jobs(status, priority, created);

CREATE TABLE IF NOT EXISTS projects (
  id TEXT PRIMARY KEY,
  name TEXT NOT NULL,
  idea TEXT NOT NULL,
  stage TEXT NOT NULL,
  created REAL NOT NULL,
  updated REAL NOT NULL,
  data TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS looks (
  listing_id INTEGER NOT NULL REFERENCES listings(id) ON DELETE CASCADE,
  component_id TEXT NOT NULL,
  verdict TEXT NOT NULL,           -- same | diff | unsure
  method TEXT NOT NULL,            -- vision | user
  detail TEXT NOT NULL,            -- {confidence, seen, differences, sizes, model}
  photo TEXT,                      -- foto yang dinilai; kalau berubah, dinilai ulang
  at REAL NOT NULL,
  PRIMARY KEY (listing_id, component_id)
);

CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT);
"""

# Kolom yang ditambahkan setelah versi pertama; database lama dilengkapi saat dibuka.
ADDED = {
    "listings": {"images": "TEXT"},
    "jobs": {"engine": "TEXT NOT NULL DEFAULT 'chrome'", "chain": "TEXT", "note": "TEXT"},
}

_local = threading.local()
_write_lock = threading.RLock()
_ready_for: str | None = None


def _open(path: str) -> sqlite3.Connection:
    conn = sqlite3.connect(path, timeout=15, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    for left in range(60, -1, -1):
        try:
            conn.execute("PRAGMA journal_mode = WAL")
            break
        except sqlite3.OperationalError:       # proses lain sedang membukanya juga; untuk perintah ini SQLite tidak menunggu sendiri
            if not left:
                raise
            time.sleep(0.25)
    return conn


def _complete(conn: sqlite3.Connection) -> None:
    """Buat tabel dan kolom yang belum ada. Satu proses mengerjakan, proses lain menunggu lalu melihat hasilnya."""
    try:
        conn.executescript("BEGIN IMMEDIATE;" + SCHEMA)
        for table, columns in ADDED.items():
            have = {r["name"] for r in conn.execute(f"PRAGMA table_info({table})")}
            for name, kind in columns.items():
                if name not in have:
                    conn.execute(f"ALTER TABLE {table} ADD COLUMN {name} {kind}")
        conn.commit()
    except BaseException:
        conn.rollback()
        raise


def connect() -> sqlite3.Connection:
    global _ready_for
    path = str(config.DB_PATH)
    conn = getattr(_local, "conn", None)
    if conn is None or getattr(_local, "path", None) != path:
        config.ensure_dirs()
        conn = _open(path)
        _local.conn, _local.path = conn, path
    if _ready_for != path:
        with _write_lock:
            _complete(conn)
            _ready_for = path
    return conn


@contextmanager
def write() -> Iterator[sqlite3.Connection]:
    """Satu penulis pada satu waktu; batal seluruhnya kalau ada galat."""
    with _write_lock:
        conn = connect()
        try:
            yield conn
            conn.commit()
        except BaseException:
            conn.rollback()
            raise


def rows(sql: str, args: tuple | dict = ()) -> list[dict[str, Any]]:
    return [dict(r) for r in connect().execute(sql, args).fetchall()]


def row(sql: str, args: tuple | dict = ()) -> dict[str, Any] | None:
    r = connect().execute(sql, args).fetchone()
    return dict(r) if r else None


def get_meta(key: str, default: Any = None) -> Any:
    r = row("SELECT value FROM meta WHERE key = ?", (key,))
    return json.loads(r["value"]) if r else default


def set_meta(key: str, value: Any) -> None:
    with write() as c:
        c.execute("INSERT INTO meta(key, value) VALUES(?, ?) ON CONFLICT(key) DO UPDATE SET value = excluded.value", (key, json.dumps(value)))


def now() -> float:
    return time.time()
