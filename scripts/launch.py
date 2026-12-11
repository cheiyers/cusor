#!/usr/bin/env python3
"""Detect local runtime, reuse existing dependencies, and start the app."""

from __future__ import annotations

import argparse
import hashlib
import os
import shutil
import socket
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BACKEND = ROOT / "backend"
FRONTEND = ROOT / "frontend"
STAMP_DIR = ROOT / ".deploy"
VENV_DIR = BACKEND / ".venv"
DEPS_DIR = BACKEND / ".deps"
REQ_FILE = BACKEND / "requirements.txt"

IMPORT_CHECK = (
    "import fastapi, uvicorn, sqlalchemy, openpyxl, jose, passlib, "
    "multipart, pydantic, bcrypt, cryptography"
)


def log(msg: str) -> None:
    print(msg, flush=True)


def fail(msg: str, code: int = 1) -> None:
    print(f"[失败] {msg}", file=sys.stderr, flush=True)
    raise SystemExit(code)


def run(cmd: list[str], cwd: Path | None = None, env: dict | None = None) -> None:
    log(" ".join(cmd))
    completed = subprocess.run(cmd, cwd=str(cwd) if cwd else None, env=env)
    if completed.returncode != 0:
        fail(f"命令执行失败: {' '.join(cmd)}")


def which(name: str) -> str | None:
    return shutil.which(name)


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def file_hash(path: Path) -> str:
    return sha256_bytes(path.read_bytes()) if path.exists() else ""


def write_stamp(name: str, value: str) -> None:
    STAMP_DIR.mkdir(parents=True, exist_ok=True)
    (STAMP_DIR / name).write_text(value + "\n", encoding="utf-8")


def read_stamp(name: str) -> str:
    path = STAMP_DIR / name
    if not path.exists():
        return ""
    return path.read_text(encoding="utf-8").strip()


def venv_python() -> Path:
    if os.name == "nt":
        return VENV_DIR / "Scripts" / "python.exe"
    return VENV_DIR / "bin" / "python"


def python_ok(exe: str | Path, extra_path: Path | None = None) -> bool:
    env = os.environ.copy()
    if extra_path is not None:
        env["PYTHONPATH"] = str(extra_path) + os.pathsep + env.get("PYTHONPATH", "")
    completed = subprocess.run(
        [str(exe), "-c", IMPORT_CHECK],
        env=env,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    return completed.returncode == 0


def check_python() -> None:
    if sys.version_info < (3, 10):
        fail(f"Python 版本过低，需要 3.10+，当前 {sys.version.split()[0]}")
    log(f"Python: {sys.executable} ({sys.version.split()[0]})")
    pip = subprocess.run(
        [sys.executable, "-m", "pip", "--version"],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    if pip.returncode != 0:
        fail("当前 Python 没有 pip，请先安装或修复 pip。")


def check_node() -> None:
    node = which("node")
    npm = which("npm")
    if not node:
        fail("未检测到 Node.js。请先安装 Node.js 18+，并确保 node 命令可用。")
    if not npm:
        fail("未检测到 npm。请重新安装 Node.js。")
    ver = subprocess.check_output([node, "-v"], text=True).strip().lstrip("v")
    major = int(ver.split(".")[0])
    npm_ver = subprocess.check_output([npm, "-v"], text=True).strip()
    log(f"Node.js: v{ver}")
    log(f"npm: {npm_ver}")
    if major < 18:
        fail(f"Node.js 版本过低，需要 18+，当前 {ver}")


def frontend_hash() -> str:
    pkg = FRONTEND / "package.json"
    lock = FRONTEND / "package-lock.json"
    data = pkg.read_bytes() + (lock.read_bytes() if lock.exists() else b"")
    return sha256_bytes(data)


def source_hash() -> str:
    digest = hashlib.sha256()
    files = [
        FRONTEND / "package.json",
        FRONTEND / "index.html",
        FRONTEND / "vite.config.js",
    ]
    src = FRONTEND / "src"
    if src.exists():
        files.extend(sorted(p for p in src.rglob("*") if p.is_file()))
    for path in files:
        if path.is_file():
            digest.update(path.read_bytes())
    return digest.hexdigest()


def vite_bin() -> Path:
    name = "vite.cmd" if os.name == "nt" else "vite"
    return FRONTEND / "node_modules" / ".bin" / name


def newest_source_mtime() -> float:
    newest = 0.0
    for path in [FRONTEND / "package.json", FRONTEND / "index.html", FRONTEND / "vite.config.js"]:
        if path.exists():
            newest = max(newest, path.stat().st_mtime)
    src = FRONTEND / "src"
    if src.exists():
        for path in src.rglob("*"):
            if path.is_file():
                newest = max(newest, path.stat().st_mtime)
    return newest


def ensure_backend(force: bool) -> tuple[str, dict]:
    """Return interpreter and env that can import backend packages."""
    req_hash = file_hash(REQ_FILE)
    stamp = read_stamp("backend-requirements.sha")
    env = os.environ.copy()
    env["PYTHONPATH"] = str(BACKEND)

    venv_py = venv_python()
    candidates: list[tuple[str, Path | None]] = []
    if venv_py.exists():
        candidates.append((str(venv_py), None))
    candidates.append((sys.executable, None))
    if DEPS_DIR.exists():
        candidates.append((sys.executable, DEPS_DIR))
        if venv_py.exists():
            candidates.append((str(venv_py), DEPS_DIR))

    if not force:
        for exe, extra in candidates:
            if python_ok(exe, extra):
                if stamp and stamp != req_hash:
                    break
                if extra is not None:
                    env["PYTHONPATH"] = str(extra) + os.pathsep + str(BACKEND)
                log(f"后端依赖已就绪，跳过下载。使用解释器: {exe}")
                if not stamp:
                    write_stamp("backend-requirements.sha", req_hash)
                return exe, env

    log("本地依赖不完整或已变更，开始安装后端依赖...")
    installed_exe = try_install_venv()
    if installed_exe and python_ok(installed_exe):
        write_stamp("backend-requirements.sha", req_hash)
        log("后端依赖安装完成。")
        return installed_exe, env

    log("虚拟环境不可用，改为安装到 backend/.deps ...")
    DEPS_DIR.mkdir(parents=True, exist_ok=True)
    run(
        [
            sys.executable,
            "-m",
            "pip",
            "install",
            "-r",
            str(REQ_FILE),
            "-t",
            str(DEPS_DIR),
        ]
    )
    if not python_ok(sys.executable, DEPS_DIR):
        fail("后端依赖安装后仍无法导入。请检查网络或 pip 配置。")
    env["PYTHONPATH"] = str(DEPS_DIR) + os.pathsep + str(BACKEND)
    write_stamp("backend-requirements.sha", req_hash)
    log("后端依赖安装完成。")
    return sys.executable, env


def try_install_venv() -> str | None:
    venv_py = venv_python()
    if not venv_py.exists():
        log("创建本地虚拟环境 backend/.venv ...")
        created = subprocess.run([sys.executable, "-m", "venv", str(VENV_DIR)])
        if created.returncode != 0 or not venv_py.exists():
            log("虚拟环境创建失败，将使用备用安装方式。")
            if VENV_DIR.exists():
                shutil.rmtree(VENV_DIR, ignore_errors=True)
            return None
    pip_cmd = [str(venv_py), "-m", "pip", "install", "-r", str(REQ_FILE)]
    completed = subprocess.run(pip_cmd)
    if completed.returncode != 0:
        log("虚拟环境内安装失败，将使用备用安装方式。")
        return None
    return str(venv_py)


def ensure_frontend(force: bool) -> None:
    fe_hash = frontend_hash()
    stamp = read_stamp("frontend-deps.sha")
    vite = vite_bin()
    node_modules = FRONTEND / "node_modules"
    ready = (not force) and vite.exists() and node_modules.exists() and (not stamp or stamp == fe_hash)
    if ready:
        log("前端依赖已就绪，跳过 npm install。")
        if not stamp:
            write_stamp("frontend-deps.sha", fe_hash)
    else:
        npm = which("npm")
        if not npm:
            fail("未检测到 npm。")
        log("安装/更新前端依赖（仅首次或 package 变更时）...")
        run([npm, "install"], cwd=FRONTEND)
        write_stamp("frontend-deps.sha", fe_hash)
        log("前端依赖安装完成。")

    dist_index = FRONTEND / "dist" / "index.html"
    src_hash = source_hash()
    build_stamp = read_stamp("frontend-build.sha")
    dist_fresh = False
    if dist_index.exists():
        dist_fresh = dist_index.stat().st_mtime >= newest_source_mtime()
    build_ready = (not force) and dist_index.exists() and (
        build_stamp == src_hash or (not build_stamp and dist_fresh)
    )
    if build_ready:
        log("前端产物已是最新，跳过构建。")
        if not build_stamp:
            write_stamp("frontend-build.sha", src_hash)
        return
    npm = which("npm")
    if not npm:
        fail("未检测到 npm。")
    log("构建前端...")
    run([npm, "run", "build"], cwd=FRONTEND)
    write_stamp("frontend-build.sha", src_hash)
    log("前端构建完成。")


def port_free(host: str, port: int) -> bool:
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        sock.bind((host if host != "0.0.0.0" else "0.0.0.0", port))
        return True
    except OSError:
        return False
    finally:
        sock.close()


def check_only() -> None:
    log("======== 环境检测 ========")
    check_python()
    check_node()
    if python_ok(sys.executable) or (venv_python().exists() and python_ok(venv_python())):
        log("后端依赖: 已可用，启动时将跳过下载")
    elif DEPS_DIR.exists() and python_ok(sys.executable, DEPS_DIR):
        log("后端依赖: 已可用（backend/.deps），启动时将跳过下载")
    else:
        log("后端依赖: 尚未就绪，首次启动会安装一次")
    if vite_bin().exists():
        log("前端依赖: 已存在，启动时将跳过重复下载")
    else:
        log("前端依赖: 尚未安装，首次启动会执行 npm install")
    if (FRONTEND / "dist" / "index.html").exists():
        log("前端构建: 已存在产物")
    else:
        log("前端构建: 尚未构建，首次启动会执行 npm run build")
    log("环境检测通过。")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--check-only", action="store_true")
    args = parser.parse_args()

    force = os.environ.get("FORCE_INSTALL", "0") == "1"
    host = os.environ.get("HOST", "0.0.0.0")
    port = int(os.environ.get("PORT", "8000"))

    if args.check_only:
        check_only()
        return

    log("======== 环境检测 ========")
    check_python()
    check_node()
    log("环境检测通过。")
    log("")

    log("======== 后端依赖 ========")
    exe, env = ensure_backend(force)
    log("")

    log("======== 前端依赖与构建 ========")
    ensure_frontend(force)
    log("")

    if not port_free(host, port):
        fail(f"端口 {port} 已被占用。可换端口启动，例如 PORT=8001")

    log("======== 启动服务 ========")
    log(f"本机访问: http://127.0.0.1:{port}")
    log(f"局域网访问: http://<本机IP>:{port}")
    log("默认账号: admin/admin123  clerk/clerk123  viewer/viewer123")
    log("如需强制重新安装依赖: FORCE_INSTALL=1")
    log("按 Ctrl+C 停止服务")
    log("")

    cmd = [
        exe,
        "-m",
        "uvicorn",
        "app.main:app",
        "--host",
        host,
        "--port",
        str(port),
    ]
    os.chdir(BACKEND)
    raise SystemExit(subprocess.call(cmd, env=env, cwd=str(BACKEND)))


if __name__ == "__main__":
    main()
