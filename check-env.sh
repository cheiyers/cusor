#!/usr/bin/env bash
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
  echo "[缺失] Python 3.10+"
  echo "可直接运行 ./start.sh，一键部署会先检查环境，缺失时自动配置后再启动。"
  exit 1
fi
exec "$PYTHON_BIN" "$ROOT/scripts/launch.py" --check-only
