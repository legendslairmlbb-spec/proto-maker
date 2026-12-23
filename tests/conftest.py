"""Semua uji memakai folder data sementara, tidak pernah menyentuh proyek pengguna."""

from __future__ import annotations

import os
import tempfile

os.environ["PROTOMAKER_DATA"] = tempfile.mkdtemp(prefix="proto-maker-uji-")
for k in ("LLM_PROVIDER", "LLM_BASE_URL", "LLM_MODEL", "LLM_API_KEY", "VISION_PROVIDER", "VISION_BASE_URL", "VISION_MODEL", "VISION_API_KEY", "APIFY_KEYS"):
    os.environ.pop(k, None)

import pytest  # noqa: E402

from protomaker import db  # noqa: E402
from protomaker.market import apify, store  # noqa: E402

apify.BASE = "http://127.0.0.1:9/v2"       # uji tidak pernah menghubungi Apify sungguhan


@pytest.fixture(scope="session", autouse=True)
def seeded():
    """Database berisi hasil baca Tokopedia yang disertakan."""
    db.connect()
    store.seed_if_empty()


@pytest.fixture
def clean_market():
    """Kembalikan data toko seperti semula setelah uji yang mengubahnya."""
    yield
    with db.write() as c:
        for t in ("looks", "matches", "price_history", "listings", "jobs"):
            c.execute(f"DELETE FROM {t}")
    db.set_meta("paused", {})
    store.seed_if_empty()
