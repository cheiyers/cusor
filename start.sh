#!/usr/bin/env bash
# One-click start for macOS/Linux. Check environment, install what is missing, then run.
set -euo pipefail
ROOT="$(cd "$(dirname "$0")" && pwd)"
cd "$ROOT"

python_ok() {
  local exe="$1"
  "$exe" -c 'import sys; raise SystemExit(0 if sys.version_info >= (3, 10) else 1)' >/dev/null 2>&1
}

find_python() {
  local cand
  for cand in python3 python; do
    if command -v "$cand" >/dev/null 2>&1 && python_ok "$cand"; then
      command -v "$cand"
      return 0
    fi
  done
  return 1
}

echo "======== 检查运行环境 ========"
PYTHON_BIN="$(find_python || true)"
if [[ -z "${PYTHON_BIN}" ]]; then
  echo "未检测到 Python 3.10+，开始自动配置缺失环境..."
  bash "$ROOT/scripts/ensure_runtime.sh"
  PYTHON_BIN="$(find_python || true)"
fi

if [[ -z "${PYTHON_BIN}" ]]; then
  echo "ERROR: 自动配置后仍未找到 Python 3.10+。" >&2
  exit 1
fi

if [[ -x "$ROOT/.deploy/runtime/node/bin/node" ]]; then
  export PATH="$ROOT/.deploy/runtime/node/bin:$PATH"
fi

exec "$PYTHON_BIN" "$ROOT/scripts/launch.py" "$@"
