#!/usr/bin/env bash
set -euo pipefail
ROOT="$(cd "$(dirname "$0")" && pwd)"
cd "$ROOT"

echo "[1/4] 安装后端依赖..."
python3 -m pip install -r backend/requirements.txt

echo "[2/4] 安装并构建前端..."
cd frontend
npm install
npm run build
cd "$ROOT"

HOST="${HOST:-0.0.0.0}"
PORT="${PORT:-8000}"

echo "[3/4] 启动服务: http://${HOST}:${PORT}"
echo "同局域网访问: http://<本机IP>:${PORT}"
echo "默认账号: admin/admin123  clerk/clerk123  viewer/viewer123"
echo "[4/4] Ctrl+C 停止服务"

cd backend
export PYTHONPATH=.
exec python3 -m uvicorn app.main:app --host "$HOST" --port "$PORT"
