#!/usr/bin/env bash
# Install missing Python 3.10+ and Node.js 18+ for one-click start.
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
RUNTIME="$ROOT/.deploy/runtime"
mkdir -p "$RUNTIME"

log() { printf '%s\n' "$*"; }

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

node_ok() {
  command -v node >/dev/null 2>&1 || return 1
  command -v npm >/dev/null 2>&1 || return 1
  local ver major
  ver="$(node -v | sed 's/^v//')"
  major="${ver%%.*}"
  [[ "$major" -ge 18 ]]
}

have_sudo() {
  if [[ "$(id -u)" -eq 0 ]]; then
    return 0
  fi
  command -v sudo >/dev/null 2>&1 && sudo -n true >/dev/null 2>&1
}

run_root() {
  if [[ "$(id -u)" -eq 0 ]]; then
    "$@"
  else
    sudo -n "$@"
  fi
}

install_python_linux() {
  if ! command -v apt-get >/dev/null 2>&1; then
    return 1
  fi
  if ! have_sudo; then
    log "需要管理员权限才能自动安装 Python。"
    return 1
  fi
  log "未检测到 Python 3.10+，正在通过 apt 安装..."
  run_root apt-get update
  run_root apt-get install -y python3 python3-pip python3-venv
}

install_node_portable() {
  local os arch triple version url archive extracted
  os="$(uname -s | tr '[:upper:]' '[:lower:]')"
  arch="$(uname -m)"
  case "$arch" in
    x86_64|amd64) arch="x64" ;;
    aarch64|arm64) arch="arm64" ;;
    *) log "当前 CPU 架构暂不支持自动安装 Node.js: $arch"; return 1 ;;
  esac
  case "$os" in
    linux) triple="linux-${arch}" ;;
    darwin) triple="darwin-${arch}" ;;
    *) return 1 ;;
  esac
  version="20.19.0"
  archive="$RUNTIME/node.tar.xz"
  log "未检测到 Node.js 18+，正在下载便携版 Node.js ${version}..."
  downloaded=0
  for url in \
    "https://npmmirror.com/mirrors/node/v${version}/node-v${version}-${triple}.tar.xz" \
    "https://nodejs.org/dist/v${version}/node-v${version}-${triple}.tar.xz"
  do
    if curl -fsSL "$url" -o "$archive"; then
      downloaded=1
      break
    fi
    log "下载失败: $url"
  done
  if [[ "$downloaded" -ne 1 ]]; then
    log "Node.js 安装包下载失败。"
    return 1
  fi
  rm -rf "$RUNTIME/node" "$RUNTIME/node-extract"
  mkdir -p "$RUNTIME/node-extract"
  tar -xJf "$archive" -C "$RUNTIME/node-extract"
  extracted="$(find "$RUNTIME/node-extract" -mindepth 1 -maxdepth 1 -type d | head -n 1)"
  mv "$extracted" "$RUNTIME/node"
  rm -rf "$RUNTIME/node-extract" "$archive"
  export PATH="$RUNTIME/node/bin:$PATH"
}

if ! find_python >/dev/null; then
  install_python_linux || true
fi
if ! find_python >/dev/null; then
  log "自动安装 Python 失败。请安装 Python 3.10+ 后重试。"
  exit 1
fi

if ! node_ok; then
  install_node_portable
fi
if ! node_ok; then
  log "自动安装 Node.js 失败。请安装 Node.js 18+ 后重试。"
  exit 1
fi

log "运行环境已就绪。"
