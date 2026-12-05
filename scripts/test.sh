#!/usr/bin/env sh
# JARVIS 2.0 - run all automated tests (Linux/macOS/CI). Expects dependencies installed.
set -eu
ROOT="$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)"
PYTHON="$ROOT/backend/.venv/bin/python"
[ -x "$PYTHON" ] || PYTHON=python3
(cd "$ROOT/backend" && "$PYTHON" -m ruff check . && "$PYTHON" -m ruff format --check . && "$PYTHON" -m mypy && "$PYTHON" -m pytest)
(cd "$ROOT/frontend" && npm run lint && npm test && npx tsc --noEmit && JARVIS_PYTHON="$PYTHON" npm run test:e2e)
