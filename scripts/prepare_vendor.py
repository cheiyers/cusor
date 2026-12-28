#!/usr/bin/env python3
"""Download offline wheels and the Windows portable Python into vendor/."""

from __future__ import annotations

import shutil
import subprocess
import sys
import urllib.request
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
VENDOR = ROOT / "vendor"
WHEELS = VENDOR / "wheels"
RUNTIME = VENDOR / "runtime" / "python"
REQ = ROOT / "backend" / "requirements.txt"
PYTHON_VERSION = "3.12.8"
EMBED_NAME = "python-3.12.8-embed-amd64.zip"
EMBED_URLS = [
    f"https://mirrors.huaweicloud.com/python/{PYTHON_VERSION}/{EMBED_NAME}",
    f"https://registry.npmmirror.com/-/binary/python/{PYTHON_VERSION}/{EMBED_NAME}",
    f"https://www.python.org/ftp/python/{PYTHON_VERSION}/{EMBED_NAME}",
]


def download(urls: list[str], dest: Path) -> None:
    dest.parent.mkdir(parents=True, exist_ok=True)
    errors: list[str] = []
    for url in urls:
        try:
            print(f"download {url}")
            request = urllib.request.Request(url, headers={"User-Agent": "order-bom-vendor"})
            with urllib.request.urlopen(request, timeout=180) as response, dest.open("wb") as handle:
                shutil.copyfileobj(response, handle)
            if dest.stat().st_size > 1024:
                return
        except Exception as exc:
            errors.append(f"{url}: {exc}")
    raise SystemExit("download failed: " + " | ".join(errors))


def download_wheels(platform: str) -> None:
    WHEELS.mkdir(parents=True, exist_ok=True)
    cmd = [
        sys.executable,
        "-m",
        "pip",
        "download",
        "-r",
        str(REQ),
        "-d",
        str(WHEELS),
        "--only-binary=:all:",
        "--python-version",
        "312",
        "--implementation",
        "cp",
        "--abi",
        "cp312",
        "--platform",
        platform,
    ]
    # abi3 wheels such as bcrypt are still selected when the requested ABI is cp312
    # only if pip is allowed to fall back. Download twice: exact ABI, then any ABI.
    subprocess.check_call(cmd)
    fallback = [item for item in cmd if item not in {"--abi", "cp312"}]
    subprocess.check_call(fallback)


def main() -> None:
    download_wheels("win_amd64")
    download_wheels("manylinux2014_x86_64")
    archive = VENDOR / "runtime" / EMBED_NAME
    download(EMBED_URLS, archive)
    if RUNTIME.exists():
        shutil.rmtree(RUNTIME)
    RUNTIME.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(archive) as zipped:
        zipped.extractall(RUNTIME)
    archive.unlink(missing_ok=True)
    print(f"wheels: {len(list(WHEELS.glob('*.whl')))}")
    print(f"python: {RUNTIME / 'python.exe'}")


if __name__ == "__main__":
    main()
