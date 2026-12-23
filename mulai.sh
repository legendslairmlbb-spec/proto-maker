#!/usr/bin/env sh
# Menjalankan Proto Maker di Linux atau macOS.
set -e
cd "$(dirname "$0")"
if [ ! -x .venv/bin/python ]; then
  echo "Menyiapkan Proto Maker untuk pertama kali. Butuh internet, sekitar 3 sampai 10 menit."
  if command -v uv >/dev/null; then uv venv --python 3.12 .venv
  else
    for v in python3.13 python3.12; do command -v "$v" >/dev/null && { "$v" -m venv .venv; break; }; done
    [ -x .venv/bin/python ] || { echo "Python 3.12 atau 3.13 belum ada. Pasang dulu, atau pasang uv dari https://docs.astral.sh/uv/"; exit 1; }
  fi
fi
if ! cmp -s requirements.txt .venv/terpasang.txt; then
  echo "Memasang pustaka..."
  if command -v uv >/dev/null; then uv pip install --python .venv/bin/python -r requirements.txt; else .venv/bin/python -m pip install --disable-pip-version-check -r requirements.txt; fi
  cp requirements.txt .venv/terpasang.txt
fi
exec .venv/bin/python -m protomaker "$@"
