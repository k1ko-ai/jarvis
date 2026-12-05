#!/usr/bin/env sh
set -eu
ROOT="$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)"
(cd "$ROOT/backend" && python -m pytest)
(cd "$ROOT/frontend" && npm test)
