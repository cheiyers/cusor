#!/usr/bin/env bash
# One-click start for macOS/Linux. Detects environment first, then reuses local dependencies.
set -euo pipefail
ROOT="$(cd "$(dirname "$0")" && pwd)"
cd "$ROOT"

PYTHON_BIN=""
for cand in python3 python; do
  if command -v "$cand" >/dev/null 2>&1; then
    PYTHON_BIN="$cand"
    break
  fi
done

if [[ -z "$PYTHON_BIN" ]]; then
  echo "ERROR: 未检测到 Python。请先安装 Python 3.10+。" >&2
  exit 1
fi

exec "$PYTHON_BIN" "$ROOT/scripts/launch.py" "$@"
