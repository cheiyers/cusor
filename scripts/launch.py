#!/usr/bin/env python3
"""Detect local runtime, install missing pieces, reuse dependencies, and start the app."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import platform
import re
import shutil
import socket
import struct
import subprocess
import sys
import tarfile
import threading
import time
import urllib.request
import webbrowser
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BACKEND = ROOT / "backend"
FRONTEND = ROOT / "frontend"
STAMP_DIR = ROOT / ".deploy"
RUNTIME_DIR = STAMP_DIR / "runtime"
VENV_DIR = BACKEND / ".venv"
DEPS_DIR = BACKEND / ".deps"
REQ_FILE = BACKEND / "requirements.txt"
VENDOR_DIR = ROOT / "vendor"
WHEEL_DIR = VENDOR_DIR / "wheels"
PACKAGE_DIR = STAMP_DIR / "packages"
BUNDLED_PYTHON = VENDOR_DIR / "runtime" / "python" / ("python.exe" if os.name == "nt" else "python")
DIST_STAMP = FRONTEND / "dist" / "source.sha"
APP_NAME = "订单BOM物料需求系统"
PORT_ATTEMPTS = 20
NODE_VERSION = "20.19.0"
PYTHON_INSTALLER_VERSION = "3.12.8"

IMPORT_CHECK = (
    "import fastapi, uvicorn, sqlalchemy, openpyxl, passlib, "
    "multipart, pydantic, bcrypt"
)


def log(msg: str) -> None:
    print(msg, flush=True)


def fail(msg: str, code: int = 1) -> None:
    print(f"[失败] {msg}", file=sys.stderr, flush=True)
    raise SystemExit(code)


def windows_cmd(cmd: list[str]) -> list[str]:
    """Run Windows .cmd/.bat tools through cmd.exe so npm.cmd can start."""
    if os.name != "nt" or not cmd:
        return cmd
    exe = cmd[0]
    if exe.lower().endswith((".cmd", ".bat")):
        return ["cmd.exe", "/d", "/c", subprocess.list2cmdline(cmd)]
    return cmd


def run(cmd: list[str], cwd: Path | None = None, env: dict | None = None) -> None:
    actual = windows_cmd(cmd)
    log(" ".join(cmd))
    completed = subprocess.run(actual, cwd=str(cwd) if cwd else None, env=env)
    if completed.returncode != 0:
        fail(f"命令执行失败: {' '.join(cmd)}")


def pip_install(exe: str, extra: list[str] | None = None) -> bool:
    extra = extra or []
    flags = ["--prefer-binary", "--disable-pip-version-check", "--upgrade"]
    # SQLAlchemy declares greenlet on Windows, but this app only uses the sync engine.
    # greenlet has no wheel for some 32-bit Python builds, so install SQLAlchemy without it.
    sqlalchemy_cmd = [
        exe,
        "-m",
        "pip",
        "install",
        *flags,
        *extra,
        "--no-deps",
        "sqlalchemy==2.0.36",
        "typing-extensions>=4.6.0",
    ]
    log(" ".join(sqlalchemy_cmd))
    if subprocess.run(sqlalchemy_cmd).returncode != 0:
        return False

    filtered = STAMP_DIR / "requirements-runtime.txt"
    STAMP_DIR.mkdir(parents=True, exist_ok=True)
    lines = [
        line
        for line in REQ_FILE.read_text(encoding="utf-8").splitlines()
        if line.strip() and not line.strip().lower().startswith("sqlalchemy")
    ]
    filtered.write_text("\n".join(lines) + "\n", encoding="utf-8")
    cmd = [exe, "-m", "pip", "install", *flags, *extra, "-r", str(filtered)]
    log(" ".join(cmd))
    return subprocess.run(cmd).returncode == 0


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


def frontend_bundled() -> bool:
    return (FRONTEND / "dist" / "index.html").exists()


def bundled_python() -> Path | None:
    if os.name == "nt" and BUNDLED_PYTHON.exists():
        return BUNDLED_PYTHON
    return None


def wheel_supported(filename: str) -> bool:
    name = filename.lower()
    if not name.endswith(".whl"):
        return False
    if name.endswith("-none-any.whl"):
        return True
    version_tag = f"cp{sys.version_info.major}{sys.version_info.minor}"
    abi_ok = version_tag in name or "abi3" in name or "-py3-" in name
    if not abi_ok:
        return False
    if os.name == "nt":
        if bitness() == 32:
            return "win32" in name and "win_amd64" not in name
        return "win_amd64" in name
    machine = platform.machine().lower()
    if machine in {"x86_64", "amd64"}:
        return "manylinux" in name and "x86_64" in name
    if machine in {"aarch64", "arm64"}:
        return "manylinux" in name and "aarch64" in name
    return False


def selected_wheels() -> list[Path]:
    if not WHEEL_DIR.exists():
        return []
    return sorted(path for path in WHEEL_DIR.glob("*.whl") if wheel_supported(path.name))


def extract_wheel(wheel: Path, dest: Path) -> None:
    with zipfile.ZipFile(wheel) as zipped:
        for info in zipped.infolist():
            name = info.filename.replace("\\", "/")
            if not name or name.endswith("/"):
                continue
            target = name
            if ".data/" in name:
                rest = name.split(".data/", 1)[1]
                kind, _, remainder = rest.partition("/")
                if kind not in {"purelib", "platlib"} or not remainder:
                    continue
                target = remainder
            out = dest / target
            out.parent.mkdir(parents=True, exist_ok=True)
            with zipped.open(info) as source, out.open("wb") as handle:
                shutil.copyfileobj(source, handle)


def vendor_stamp() -> str:
    digest = hashlib.sha256()
    for wheel in selected_wheels():
        digest.update(wheel.name.encode())
        digest.update(str(wheel.stat().st_size).encode())
    digest.update(f"{sys.version_info.major}.{sys.version_info.minor}.{bitness()}".encode())
    return digest.hexdigest()


def prepare_bundled_python() -> None:
    exe = bundled_python()
    if exe is None:
        return
    pth_files = list(exe.parent.glob("python*._pth"))
    if not pth_files:
        return
    zip_name = "python312.zip"
    for candidate in exe.parent.glob("python*.zip"):
        zip_name = candidate.name
        break
    lines = [zip_name, ".", str(PACKAGE_DIR), str(BACKEND), "import site"]
    pth_files[0].write_text("\n".join(lines) + "\n", encoding="utf-8")


def unpack_vendor_packages(force: bool = False) -> bool:
    wheels = selected_wheels()
    if not wheels:
        return False
    stamp = vendor_stamp()
    if not force and read_stamp("vendor-packages.sha") == stamp and PACKAGE_DIR.exists():
        return True
    if PACKAGE_DIR.exists():
        shutil.rmtree(PACKAGE_DIR)
    PACKAGE_DIR.mkdir(parents=True, exist_ok=True)
    log(f"正在从项目目录安装离线依赖，共 {len(wheels)} 个包...")
    for wheel in wheels:
        extract_wheel(wheel, PACKAGE_DIR)
    write_stamp("vendor-packages.sha", stamp)
    return True


def prefer_bundled_python() -> None:
    exe = bundled_python()
    if exe is None:
        return
    if Path(sys.executable).resolve() == exe.resolve():
        prepare_bundled_python()
        return
    log(f"使用项目内置 Python: {exe}")
    prepare_bundled_python()
    raise SystemExit(subprocess.call([str(exe), str(Path(__file__).resolve()), *sys.argv[1:]]))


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


def bitness(exe: str | None = None) -> int:
    if exe is None or Path(exe).resolve() == Path(sys.executable).resolve():
        return struct.calcsize("P") * 8
    try:
        out = subprocess.check_output(
            [exe, "-c", "import struct; print(struct.calcsize('P') * 8)"],
            text=True,
            stderr=subprocess.DEVNULL,
            timeout=15,
        )
        return int(out.strip())
    except Exception:
        return 0


def usable_python(exe: str) -> bool:
    try:
        out = subprocess.check_output(
            [exe, "-c", "import sys; print(sys.version_info[0], sys.version_info[1])"],
            text=True,
            stderr=subprocess.DEVNULL,
            timeout=15,
        )
        major, minor = [int(x) for x in out.split()]
        return (major, minor) >= (3, 10)
    except Exception:
        return False


def find_64bit_python() -> str | None:
    candidates: list[str] = []
    if os.name == "nt":
        try:
            listed = subprocess.check_output(
                ["py", "-0p"],
                text=True,
                stderr=subprocess.STDOUT,
                errors="replace",
                timeout=15,
            )
            candidates.extend(re.findall(r"[A-Za-z]:\\[^\r\n]*?python\.exe", listed, flags=re.I))
        except Exception:
            pass
        roots = [
            Path(os.environ.get("LOCALAPPDATA", "")) / "Programs" / "Python",
            Path(os.environ.get("PROGRAMFILES", r"C:\Program Files")),
            Path(os.environ.get("PROGRAMFILES(X86)", r"C:\Program Files (x86)")),
        ]
        for root in roots:
            if not root.exists():
                continue
            candidates.extend(str(p) for p in root.glob("Python*/python.exe"))
            candidates.extend(str(p) for p in root.glob("Python*/*/python.exe"))
    for name in ("python", "python3"):
        found = which(name)
        if found:
            candidates.append(found)

    seen: set[str] = set()
    for cand in candidates:
        path = str(Path(cand))
        key = path.lower()
        if key in seen or not Path(path).exists():
            continue
        seen.add(key)
        if usable_python(path) and bitness(path) == 64:
            return path
    return None


def prefer_64bit_python() -> None:
    if os.environ.get("BOM_LAUNCH_64") == "1":
        return
    if bitness() == 64:
        return
    chosen = find_64bit_python()
    if not chosen:
        log("当前是 32 位 Python，未找到可用的 64 位 Python，将继续使用当前解释器。")
        return
    log(f"当前是 32 位 Python，改用 64 位解释器: {chosen}")
    env = os.environ.copy()
    env["BOM_LAUNCH_64"] = "1"
    raise SystemExit(subprocess.call([chosen, str(Path(__file__).resolve()), *sys.argv[1:]], env=env))


def prepend_path(directory: Path) -> None:
    if not directory.exists():
        return
    current = os.environ.get("PATH", "")
    text = str(directory)
    parts = current.split(os.pathsep) if current else []
    if text not in parts:
        os.environ["PATH"] = text + os.pathsep + current


def portable_node_bin() -> Path:
    node_home = RUNTIME_DIR / "node"
    return node_home if os.name == "nt" else node_home / "bin"


def refresh_runtime_path() -> None:
    prepend_path(portable_node_bin())
    if os.name == "nt":
        for directory in (
            Path(os.environ.get("PROGRAMFILES", r"C:\Program Files")) / "nodejs",
            Path(os.environ.get("PROGRAMFILES(X86)", r"C:\Program Files (x86)")) / "nodejs",
            Path(os.environ.get("LOCALAPPDATA", "")) / "Programs" / "Python" / "Python312",
            Path(os.environ.get("LOCALAPPDATA", "")) / "Programs" / "Python" / "Python312" / "Scripts",
            Path(os.environ.get("LOCALAPPDATA", "")) / "Programs" / "Python" / "Python313",
            Path(os.environ.get("LOCALAPPDATA", "")) / "Programs" / "Python" / "Python313" / "Scripts",
        ):
            prepend_path(directory)


def command_version(exe: str, args: list[str]) -> str:
    try:
        return subprocess.check_output(
            windows_cmd([exe, *args]),
            text=True,
            stderr=subprocess.DEVNULL,
            timeout=20,
        ).strip()
    except Exception:
        return ""


def pip_available(exe: str | None = None) -> bool:
    completed = subprocess.run(
        [exe or sys.executable, "-m", "pip", "--version"],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    return completed.returncode == 0


def node_major() -> int | None:
    node = which("node")
    if not node:
        return None
    ver = command_version(node, ["-v"]).lstrip("v")
    if not ver:
        return None
    try:
        return int(ver.split(".")[0])
    except ValueError:
        return None


def npm_ready() -> bool:
    npm = which("npm")
    if not npm:
        return False
    return bool(command_version(npm, ["-v"]))


def node_ready() -> bool:
    major = node_major()
    return bool(which("node") and npm_ready() and major is not None and major >= 18)


def machine_arch() -> str:
    machine = platform.machine().lower()
    if machine in {"x86_64", "amd64"}:
        return "x64"
    if machine in {"aarch64", "arm64"}:
        return "arm64"
    if machine in {"x86", "i386", "i686"}:
        return "x86"
    return machine


def download(url: str, dest: Path) -> None:
    dest.parent.mkdir(parents=True, exist_ok=True)
    log(f"下载 {url}")
    request = urllib.request.Request(url, headers={"User-Agent": "order-bom-deploy"})
    with urllib.request.urlopen(request, timeout=180) as response, dest.open("wb") as handle:
        shutil.copyfileobj(response, handle)


def download_first(urls: list[str], dest: Path) -> None:
    errors: list[str] = []
    for url in urls:
        try:
            if dest.exists():
                dest.unlink()
            download(url, dest)
            if dest.exists() and dest.stat().st_size > 1024:
                return
            errors.append(f"{url}: 文件不完整")
        except Exception as exc:
            errors.append(f"{url}: {exc}")
            if dest.exists():
                dest.unlink()
    fail("下载失败，已尝试: " + " | ".join(errors))


def run_quiet(cmd: list[str]) -> bool:
    completed = subprocess.run(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    return completed.returncode == 0


def can_sudo() -> bool:
    if os.name == "nt":
        return False
    if hasattr(os, "geteuid") and os.geteuid() == 0:
        return True
    return bool(which("sudo") and run_quiet(["sudo", "-n", "true"]))


def run_root(cmd: list[str]) -> bool:
    if hasattr(os, "geteuid") and os.geteuid() == 0:
        full = cmd
    elif which("sudo"):
        full = ["sudo", "-n", *cmd]
    else:
        return False
    log(" ".join(full))
    return subprocess.run(full).returncode == 0


def install_python_packages_linux(packages: list[str]) -> bool:
    if not which("apt-get") or not can_sudo():
        return False
    if not run_root(["apt-get", "update"]):
        return False
    return run_root(["apt-get", "install", "-y", *packages])


def install_with_winget(package_id: str) -> bool:
    winget = which("winget")
    if not winget:
        return False
    log(f"正在通过 winget 安装 {package_id} ...")
    completed = subprocess.run(
        [
            winget,
            "install",
            "-e",
            "--id",
            package_id,
            "--accept-package-agreements",
            "--accept-source-agreements",
            "--disable-interactivity",
        ]
    )
    refresh_runtime_path()
    return completed.returncode == 0


def find_usable_python() -> str | None:
    refresh_runtime_path()
    candidates: list[str] = [sys.executable]
    if os.name == "nt":
        try:
            listed = subprocess.check_output(
                ["py", "-0p"],
                text=True,
                stderr=subprocess.STDOUT,
                errors="replace",
                timeout=15,
            )
            candidates.extend(re.findall(r"[A-Za-z]:\\[^\r\n]*?python\.exe", listed, flags=re.I))
        except Exception:
            pass
        roots = [
            Path(os.environ.get("LOCALAPPDATA", "")) / "Programs" / "Python",
            Path(os.environ.get("PROGRAMFILES", r"C:\Program Files")),
        ]
        for root in roots:
            if root.exists():
                candidates.extend(str(p) for p in root.glob("Python*/python.exe"))
    for name in ("python3", "python", "python3.12", "python3.11", "python3.10"):
        found = which(name)
        if found:
            candidates.append(found)
    seen: set[str] = set()
    for cand in candidates:
        path = str(Path(cand))
        key = path.lower()
        if key in seen or not Path(path).exists():
            continue
        seen.add(key)
        if usable_python(path):
            return path
    return None


def reexec(exe: str) -> None:
    if Path(exe).resolve() == Path(sys.executable).resolve():
        return
    log(f"改用已安装的 Python: {exe}")
    env = os.environ.copy()
    raise SystemExit(subprocess.call([exe, str(Path(__file__).resolve()), *sys.argv[1:]], env=env))


def install_python() -> None:
    log("正在自动安装 Python 3.10+ ...")
    if os.name == "nt":
        if not install_with_winget("Python.Python.3.12"):
            arch = machine_arch()
            if arch == "arm64":
                filename = f"python-{PYTHON_INSTALLER_VERSION}-arm64.exe"
            elif arch == "x86":
                filename = f"python-{PYTHON_INSTALLER_VERSION}.exe"
            else:
                filename = f"python-{PYTHON_INSTALLER_VERSION}-amd64.exe"
            installer = RUNTIME_DIR / filename
            download_first(
                [
                    f"https://registry.npmmirror.com/-/binary/python/{PYTHON_INSTALLER_VERSION}/{filename}",
                    f"https://mirrors.huaweicloud.com/python/{PYTHON_INSTALLER_VERSION}/{filename}",
                    f"https://www.python.org/ftp/python/{PYTHON_INSTALLER_VERSION}/{filename}",
                ],
                installer,
            )
            log("正在静默安装 Python ...")
            completed = subprocess.run(
                [
                    str(installer),
                    "/quiet",
                    "InstallAllUsers=0",
                    "PrependPath=1",
                    "Include_launcher=1",
                    "Include_pip=1",
                    "Include_test=0",
                ]
            )
            if completed.returncode != 0:
                fail("Python 自动安装失败。")
        refresh_runtime_path()
        return
    if sys.platform == "darwin" and which("brew"):
        log("正在通过 Homebrew 安装 Python ...")
        subprocess.run(["brew", "install", "python@3.12"])
        refresh_runtime_path()
        return
    if install_python_packages_linux(["python3", "python3-pip", "python3-venv"]):
        refresh_runtime_path()
        return
    fail("无法自动安装 Python 3.10+。请安装后重新运行一键部署。")


def ensure_python() -> None:
    if sys.version_info >= (3, 10):
        return
    log(f"当前 Python {sys.version.split()[0]} 低于 3.10，开始自动配置...")
    found = find_usable_python()
    if found and Path(found).resolve() != Path(sys.executable).resolve():
        reexec(found)
    install_python()
    found = find_usable_python()
    if not found:
        fail("自动安装后仍未找到 Python 3.10+。")
    reexec(found)
    if sys.version_info < (3, 10):
        fail(f"Python 版本过低，需要 3.10+，当前 {sys.version.split()[0]}")


def ensure_pip() -> None:
    if pip_available():
        return
    log("当前 Python 缺少 pip，正在自动修复...")
    subprocess.run([sys.executable, "-m", "ensurepip", "--upgrade"])
    if pip_available():
        log("pip 已修复。")
        return
    if os.name != "nt" and sys.platform != "darwin":
        install_python_packages_linux(["python3-pip", "python3-venv"])
    if sys.platform == "darwin" and which("brew"):
        subprocess.run(["brew", "install", "python@3.12"])
    if not pip_available():
        fail("无法自动安装 pip。请修复当前 Python 的 pip 后重试。")
    log("pip 已安装。")


def ensure_venv_support() -> None:
    completed = subprocess.run(
        [sys.executable, "-c", "import venv, ensurepip"],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    if completed.returncode == 0:
        return
    log("当前 Python 缺少 venv，尝试自动补齐...")
    if os.name != "nt" and sys.platform != "darwin":
        install_python_packages_linux(["python3-venv"])
    # venv is optional because backend dependencies can fall back to backend/.deps.


def node_download_spec() -> tuple[str, str]:
    arch = machine_arch()
    if os.name == "nt":
        if arch == "arm64":
            triple = "win-arm64"
        elif arch == "x86":
            triple = "win-x86"
        else:
            triple = "win-x64"
        filename = f"node-v{NODE_VERSION}-{triple}.zip"
    elif sys.platform == "darwin":
        triple = "darwin-arm64" if arch == "arm64" else "darwin-x64"
        filename = f"node-v{NODE_VERSION}-{triple}.tar.xz"
    else:
        if arch not in {"x64", "arm64"}:
            fail(f"当前 CPU 架构暂不支持自动安装 Node.js: {arch}")
        triple = f"linux-{arch}"
        filename = f"node-v{NODE_VERSION}-{triple}.tar.xz"
    return f"https://nodejs.org/dist/v{NODE_VERSION}/{filename}", filename


def node_download_urls() -> tuple[list[str], str]:
    _url, filename = node_download_spec()
    return [
        f"https://npmmirror.com/mirrors/node/v{NODE_VERSION}/{filename}",
        f"https://nodejs.org/dist/v{NODE_VERSION}/{filename}",
    ], filename


def install_portable_node() -> None:
    urls, filename = node_download_urls()
    archive = RUNTIME_DIR / filename
    extract_dir = RUNTIME_DIR / "node-extract"
    target = RUNTIME_DIR / "node"
    log(f"正在下载便携版 Node.js {NODE_VERSION} ...")
    download_first(urls, archive)
    if extract_dir.exists():
        shutil.rmtree(extract_dir)
    extract_dir.mkdir(parents=True, exist_ok=True)
    if filename.endswith(".zip"):
        with zipfile.ZipFile(archive) as zipped:
            zipped.extractall(extract_dir)
    else:
        with tarfile.open(archive, "r:xz") as tar:
            tar.extractall(extract_dir)
    children = [path for path in extract_dir.iterdir() if path.is_dir()]
    if not children:
        fail("Node.js 安装包解压失败。")
    if target.exists():
        shutil.rmtree(target)
    shutil.move(str(children[0]), str(target))
    shutil.rmtree(extract_dir, ignore_errors=True)
    archive.unlink(missing_ok=True)
    refresh_runtime_path()


def install_node() -> None:
    # Prefer a project-local runtime so one-click deploy does not require admin rights.
    try:
        install_portable_node()
        if node_ready():
            return
    except Exception as exc:
        log(f"便携版 Node.js 安装未完成: {exc}")

    if os.name == "nt" and install_with_winget("OpenJS.NodeJS.LTS") and node_ready():
        return
    if sys.platform == "darwin" and which("brew"):
        log("正在通过 Homebrew 安装 Node.js ...")
        subprocess.run(["brew", "install", "node"])
        refresh_runtime_path()
        if node_ready():
            return
    if os.name != "nt" and sys.platform != "darwin" and which("apt-get") and can_sudo():
        log("正在通过 apt 安装 Node.js ...")
        if install_python_packages_linux(["nodejs", "npm"]):
            refresh_runtime_path()
            if node_ready():
                return
    fail("无法自动安装 Node.js 18+。请检查网络后重试。")


def ensure_node() -> None:
    refresh_runtime_path()
    if node_ready():
        return
    major = node_major()
    if major is not None and major < 18:
        log(f"当前 Node.js 版本过低（{major}），需要 18+，开始自动配置...")
    elif not which("node"):
        log("未检测到 Node.js，开始自动配置...")
    elif not which("npm"):
        log("未检测到 npm，开始自动配置...")
    else:
        log("Node.js 环境不完整，开始自动配置...")
    install_node()
    refresh_runtime_path()
    if not node_ready():
        fail("自动配置后 Node.js 仍不可用。")


def report_runtime() -> list[str]:
    missing: list[str] = []
    if sys.version_info < (3, 10):
        missing.append(f"Python 3.10+（当前 {sys.version.split()[0]}）")
        log(f"Python: 不符合，当前 {sys.version.split()[0]}")
    else:
        log(f"Python: {sys.executable} ({sys.version.split()[0]}, {bitness()} 位)")
    if pip_available():
        log(f"pip: {command_version(sys.executable, ['-m', 'pip', '--version'])}")
    elif selected_wheels():
        log(f"pip: 当前解释器没有 pip，将使用项目内离线依赖包 {len(selected_wheels())} 个")
    else:
        missing.append("pip")
        log("pip: 缺失")
    if frontend_bundled():
        log("前端: 已包含构建产物，运行时不需要 Node.js")
        return missing
    node = which("node")
    npm = which("npm")
    if node and npm and node_ready():
        log(f"Node.js: {command_version(node, ['-v'])}")
        log(f"npm: {command_version(npm, ['-v'])}")
    else:
        if not node:
            missing.append("Node.js 18+")
            log("Node.js: 缺失")
        elif not node_ready():
            missing.append("Node.js 18+")
            log(f"Node.js: 不符合，当前 {command_version(node, ['-v']) or '未知'}")
        if not npm_ready():
            missing.append("npm")
            log("npm: 缺失或无法运行")
    return missing


def ensure_runtime() -> None:
    refresh_runtime_path()
    log("======== 环境检测 ========")
    missing = report_runtime()
    if not missing:
        log("环境已满足，无需额外安装运行环境。")
        return
    log("环境不符合，缺少: " + "、".join(missing))
    log("======== 自动配置缺失环境 ========")
    ensure_python()
    if not selected_wheels():
        ensure_pip()
        ensure_venv_support()
    if not frontend_bundled():
        ensure_node()
    log("======== 复查运行环境 ========")
    still_missing = report_runtime()
    if still_missing:
        fail("自动配置后仍缺少: " + "、".join(still_missing))
    log("缺失环境已自动配置完成。")


def check_python() -> None:
    if sys.version_info < (3, 10):
        fail(f"Python 版本过低，需要 3.10+，当前 {sys.version.split()[0]}")
    log(f"Python: {sys.executable} ({sys.version.split()[0]}, {bitness()} 位)")
    if not pip_available() and not selected_wheels():
        fail("当前 Python 没有 pip，请先安装或修复 pip。")


def check_node() -> None:
    if frontend_bundled():
        log("前端: 已包含构建产物，运行时不需要 Node.js")
        return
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
            # Git may check text files out with CRLF on Windows.
            digest.update(path.read_bytes().replace(b"\r\n", b"\n"))
    return digest.hexdigest()


def dist_matches_source() -> bool:
    return DIST_STAMP.exists() and DIST_STAMP.read_text(encoding="utf-8").strip() == source_hash()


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

    if selected_wheels():
        unpack_vendor_packages(force)
        prepare_bundled_python()
        if python_ok(sys.executable, PACKAGE_DIR):
            env["PYTHONPATH"] = str(PACKAGE_DIR) + os.pathsep + str(BACKEND)
            log(f"已使用项目内离线依赖。解释器: {sys.executable}")
            return sys.executable, env
        log("项目内离线依赖未能直接导入，改为其他安装方式。")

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
    if not pip_install(sys.executable, ["-t", str(DEPS_DIR)]):
        hint = ""
        if bitness() == 32:
            hint = " 当前是 32 位 Python。如本机已安装 64 位 Python 3.10+，请把它加入 PATH 后重试。"
        fail("后端依赖安装失败。请检查网络，或确认当前 Python 能安装预编译依赖包。" + hint)
    if not python_ok(sys.executable, DEPS_DIR):
        fail("后端依赖安装后仍无法导入。请检查网络或 pip 配置。")
    env["PYTHONPATH"] = str(DEPS_DIR) + os.pathsep + str(BACKEND)
    write_stamp("backend-requirements.sha", req_hash)
    log("后端依赖安装完成。")
    return sys.executable, env


def venv_has_pip(exe: Path) -> bool:
    if not exe.exists():
        return False
    completed = subprocess.run(
        [str(exe), "-m", "pip", "--version"],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    return completed.returncode == 0


def try_install_venv() -> str | None:
    venv_py = venv_python()
    if venv_py.exists() and not venv_has_pip(venv_py):
        log("已有虚拟环境缺少 pip，重新创建...")
        shutil.rmtree(VENV_DIR, ignore_errors=True)
    if not venv_py.exists():
        log("创建本地虚拟环境 backend/.venv ...")
        created = subprocess.run([sys.executable, "-m", "venv", str(VENV_DIR)])
        if created.returncode != 0 or not venv_py.exists():
            log("虚拟环境创建失败，将使用备用安装方式。")
            if VENV_DIR.exists():
                shutil.rmtree(VENV_DIR, ignore_errors=True)
            return None
    if not pip_install(str(venv_py)):
        log("虚拟环境内安装失败，将使用备用安装方式。")
        return None
    return str(venv_py)


def ensure_frontend(force: bool) -> None:
    if frontend_bundled() and not force and (dist_matches_source() or not node_ready()):
        log("前端构建产物已在项目目录中，跳过 npm install 和构建。")
        return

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
    DIST_STAMP.write_text(src_hash + "\n", encoding="utf-8")
    log("前端构建完成。")


def port_free(host: str, port: int) -> bool:
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        # On Windows SO_REUSEADDR can succeed on a port that is already in use.
        if os.name == "nt":
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        else:
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        sock.bind((host, port))
        return True
    except OSError:
        return False
    finally:
        sock.close()


def instance_id() -> str:
    """Must match instance_id in backend/app/main.py."""
    return hashlib.sha256(str(ROOT).encode("utf-8")).hexdigest()[:12]


def running_app(port: int) -> dict | None:
    """Return the health payload if this system is what listens on the port."""
    try:
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        with opener.open(f"http://127.0.0.1:{port}/api/health", timeout=2) as response:
            payload = json.loads(response.read().decode("utf-8"))
    except Exception:
        return None
    if isinstance(payload, dict) and payload.get("app") == APP_NAME:
        return payload
    return None


def choose_port(host: str, port: int, explicit: bool) -> tuple[int, bool]:
    """Return the port to use and whether this folder's service already runs there."""
    if port_free(host, port):
        return port, False
    owner = running_app(port)
    if owner and owner.get("instance") == instance_id():
        return port, True
    if explicit:
        fail(f"指定的端口 {port} 已被占用，请换一个端口。")
    if owner:
        log(f"端口 {port} 上已有另一份本系统在运行（旧版本，或在其他文件夹中启动）。")
        log("注意: 每个文件夹的数据各自独立。如不再需要旧的那份，请关闭它的窗口。")
    else:
        log(f"端口 {port} 已被其他程序占用。")
    for candidate in range(port + 1, port + PORT_ATTEMPTS + 1):
        if port_free(host, candidate):
            log(f"自动改用端口 {candidate}。")
            return candidate, False
        owner = running_app(candidate)
        if owner and owner.get("instance") == instance_id():
            return candidate, True
    fail(f"端口 {port} 到 {port + PORT_ATTEMPTS} 都不可用。请关闭占用端口的程序后重试。")


def open_browser_when_ready(port: int) -> None:
    for _ in range(120):
        if running_app(port):
            webbrowser.open(f"http://127.0.0.1:{port}")
            return
        time.sleep(1)


def check_only() -> None:
    refresh_runtime_path()
    log("======== 环境检测 ========")
    check_python()
    check_node()
    if python_ok(sys.executable) or (venv_python().exists() and python_ok(venv_python())):
        log("后端依赖: 已可用，启动时将跳过下载")
    elif DEPS_DIR.exists() and python_ok(sys.executable, DEPS_DIR):
        log("后端依赖: 已可用（backend/.deps），启动时将跳过下载")
    elif selected_wheels():
        log(f"后端依赖: 项目目录已包含 {len(selected_wheels())} 个离线包，启动时直接使用")
    else:
        log("后端依赖: 尚未就绪，首次启动会安装一次")
    if dist_matches_source():
        log("前端依赖: 不需要，将直接使用已构建的前端")
    elif vite_bin().exists():
        log("前端依赖: 已存在，启动时将跳过重复下载")
    else:
        log("前端依赖: 尚未安装，首次启动会执行 npm install")
    if (FRONTEND / "dist" / "index.html").exists():
        log("前端构建: 已存在产物")
    else:
        log("前端构建: 尚未构建，首次启动会执行 npm run build")
    log("环境检测通过。")


def use_utf8_output() -> None:
    # Redirected output on Windows uses a legacy code page that may lack Chinese.
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")


def main() -> None:
    use_utf8_output()
    parser = argparse.ArgumentParser()
    parser.add_argument("--check-only", action="store_true")
    args = parser.parse_args()

    force = os.environ.get("FORCE_INSTALL", "0") == "1"
    host = os.environ.get("HOST", "0.0.0.0")
    port_setting = os.environ.get("PORT", "").strip()
    port = int(port_setting or "8000")

    prefer_bundled_python()
    prefer_64bit_python()
    refresh_runtime_path()
    prepare_bundled_python()

    if args.check_only:
        check_only()
        return

    ensure_runtime()
    log("")

    log("======== 后端依赖 ========")
    exe, env = ensure_backend(force)
    log("")

    log("======== 前端依赖与构建 ========")
    ensure_frontend(force)
    log("")

    port, already_running = choose_port(host, port, explicit=bool(port_setting))
    if already_running:
        log(f"系统已在运行，无需重复启动: http://127.0.0.1:{port}")
        log("如刚更新过程序，请先关闭原来的运行窗口，再重新启动。")
        if os.name == "nt":
            webbrowser.open(f"http://127.0.0.1:{port}")
            try:
                input("按回车键关闭本窗口...")
            except EOFError:
                pass
        return

    log("======== 启动服务 ========")
    log(f"本机访问: http://127.0.0.1:{port}")
    log(f"局域网访问: http://<本机IP>:{port}")
    log("默认账号: admin/admin123  clerk/clerk123  viewer/viewer123")
    log("如需强制重新安装依赖: FORCE_INSTALL=1")
    log("按 Ctrl+C 停止服务")
    log("")

    cmd = [
        exe,
        "-X",
        "utf8",
        "-m",
        "uvicorn",
        "app.main:app",
        "--host",
        host,
        "--port",
        str(port),
    ]
    os.chdir(BACKEND)
    if os.name == "nt":
        threading.Thread(target=open_browser_when_ready, args=(port,), daemon=True).start()
    raise SystemExit(subprocess.call(cmd, env=env, cwd=str(BACKEND)))


if __name__ == "__main__":
    main()
