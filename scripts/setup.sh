#!/usr/bin/env bash
set -eu
cd "$(dirname "$0")/.."

# Use a supported interpreter even when the system python3 is newer.
if [ -n "${PYTHON_BIN:-}" ]; then
  project_python="$PYTHON_BIN"
elif command -v python3.12 >/dev/null; then
  project_python=python3.12
elif command -v python3.11 >/dev/null; then
  project_python=python3.11
else
  project_python=python3
fi
"$project_python" -c 'import sys; sys.exit(0 if sys.version_info[:2] in {(3, 11), (3, 12)} else "Install Python 3.11 or 3.12, or set PYTHON_BIN to its path.")'
"$project_python" -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python scripts/fetch_voice.py
.venv/bin/python embeddings.py   # pinned all-MiniLM-L6-v2 (ONNX), hash-checked
.venv/bin/python catalog.py
