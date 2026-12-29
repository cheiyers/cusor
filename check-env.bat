@echo off
setlocal EnableExtensions
cd /d "%~dp0"
chcp 65001 >nul
echo ======== 仅检测部署环境，不启动服务 ========

set "PYTHON_EXE="
set "PYTHON_ARGS="
if exist "%~dp0vendor\runtime\python\python.exe" set "PYTHON_EXE=%~dp0vendor\runtime\python\python.exe"
if not defined PYTHON_EXE (
  where py >nul 2>&1
  if not errorlevel 1 (
    py -3 -c "import sys; raise SystemExit(0 if sys.version_info>=(3,10) else 1)" >nul 2>&1
    if not errorlevel 1 set "PYTHON_EXE=py"& set "PYTHON_ARGS=-3"
  )
)
if not defined PYTHON_EXE (
  where python >nul 2>&1
  if not errorlevel 1 (
    python -c "import sys; raise SystemExit(0 if sys.version_info>=(3,10) else 1)" >nul 2>&1
    if not errorlevel 1 set "PYTHON_EXE=python"
  )
)
if not defined PYTHON_EXE (
  where python3 >nul 2>&1
  if not errorlevel 1 (
    python3 -c "import sys; raise SystemExit(0 if sys.version_info>=(3,10) else 1)" >nul 2>&1
    if not errorlevel 1 set "PYTHON_EXE=python3"
  )
)
if not defined PYTHON_EXE (
  echo [失败] 未检测到可用的 Python 3.10+。
  echo 可直接运行 start.bat。一键部署会先检查环境，缺失时自动配置后再启动。
  pause
  exit /b 1
)

"%PYTHON_EXE%" %PYTHON_ARGS% "%~dp0scripts\launch.py" --check-only
echo.
pause
