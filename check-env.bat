@echo off
setlocal EnableExtensions
cd /d "%~dp0"
chcp 65001 >nul
echo ======== 仅检测部署环境，不启动服务 ========

set "PYTHON_CMD="
where py >nul 2>&1
if not errorlevel 1 (
  py -3 -c "import sys; raise SystemExit(0 if sys.version_info>=(3,10) else 1)" >nul 2>&1
  if not errorlevel 1 set "PYTHON_CMD=py -3"
)
if not defined PYTHON_CMD (
  where python >nul 2>&1
  if not errorlevel 1 (
    python -c "import sys; raise SystemExit(0 if sys.version_info>=(3,10) else 1)" >nul 2>&1
    if not errorlevel 1 set "PYTHON_CMD=python"
  )
)
if not defined PYTHON_CMD (
  where python3 >nul 2>&1
  if not errorlevel 1 (
    python3 -c "import sys; raise SystemExit(0 if sys.version_info>=(3,10) else 1)" >nul 2>&1
    if not errorlevel 1 set "PYTHON_CMD=python3"
  )
)
if not defined PYTHON_CMD (
  echo [失败] 未检测到可用的 Python 3.10+。
  echo 请安装 Python，并勾选 "Add python.exe to PATH"。
  pause
  exit /b 1
)

%PYTHON_CMD% "%~dp0scripts\launch.py" --check-only
echo.
pause
