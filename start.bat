@echo off
setlocal EnableExtensions
cd /d "%~dp0"
chcp 65001 >nul

echo ======== 检查运行环境 ========
call :find_python
if not defined PYTHON_CMD (
  echo 未检测到 Python 3.10+，开始自动配置缺失环境...
  powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0scripts\ensure_runtime.ps1"
  if errorlevel 1 (
    echo [失败] 自动配置运行环境失败。
    pause
    exit /b 1
  )
  call :find_python
)
if not defined PYTHON_CMD (
  echo [失败] 自动配置后仍未找到 Python 3.10+。
  pause
  exit /b 1
)

if exist "%~dp0.deploy\runtime\node\node.exe" set "PATH=%~dp0.deploy\runtime\node;%PATH%"

%PYTHON_CMD% "%~dp0scripts\launch.py" %*
if errorlevel 1 (
  echo.
  echo 部署失败。请把上面的报错信息发给管理员排查。
  pause
  exit /b 1
)
exit /b 0

:find_python
set "PYTHON_CMD="
if exist "%ProgramFiles%\nodejs\node.exe" set "PATH=%ProgramFiles%\nodejs;%PATH%"
if exist "%~dp0.deploy\runtime\node\node.exe" set "PATH=%~dp0.deploy\runtime\node;%PATH%"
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
exit /b 0
