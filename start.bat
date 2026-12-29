@echo off
setlocal EnableExtensions
cd /d "%~dp0"
chcp 65001 >nul

echo ======== 检查运行环境 ========
set "PYTHON_EXE="
set "PYTHON_ARGS="
set "NODE_OK="
call :refresh_path
if exist "%~dp0vendor\runtime\python\python.exe" (
  set "PYTHON_EXE=%~dp0vendor\runtime\python\python.exe"
  echo 使用项目内置 Python。
)
if not defined PYTHON_EXE call :find_python
if exist "%~dp0frontend\dist\index.html" (
  set "NODE_OK=1"
  echo 前端已构建，运行时不需要 Node.js。
)
if not defined NODE_OK call :find_node
if not defined PYTHON_EXE goto :setup
if not defined NODE_OK goto :setup
goto :launch

:setup
echo 运行环境不完整，开始自动配置缺失环境...
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0scripts\ensure_runtime.ps1"
if errorlevel 1 (
  echo [失败] 自动配置运行环境失败。
  echo 请查看上面的具体原因。常见情况是下载被拦截，或安装后仍未找到 Python / Node.js。
  pause
  exit /b 1
)
call :refresh_path
call :find_python
call :find_node
if not defined PYTHON_EXE (
  echo [失败] 自动配置后仍未找到 Python 3.10+。
  pause
  exit /b 1
)
if not defined NODE_OK (
  echo [失败] 自动配置后仍未找到 Node.js 18+。
  pause
  exit /b 1
)

:launch
"%PYTHON_EXE%" %PYTHON_ARGS% "%~dp0scripts\launch.py" %*
if errorlevel 1 (
  echo.
  echo 部署失败。请把上面的报错信息发给管理员排查。
  pause
  exit /b 1
)
exit /b 0

:refresh_path
if exist "%ProgramFiles%\nodejs\node.exe" set "PATH=%ProgramFiles%\nodejs;%PATH%"
if exist "%~dp0.deploy\runtime\node\node.exe" set "PATH=%~dp0.deploy\runtime\node;%PATH%"
if exist "%LocalAppData%\Programs\Python\Python312\python.exe" set "PATH=%LocalAppData%\Programs\Python\Python312;%LocalAppData%\Programs\Python\Python312\Scripts;%PATH%"
if exist "%LocalAppData%\Programs\Python\Python313\python.exe" set "PATH=%LocalAppData%\Programs\Python\Python313;%LocalAppData%\Programs\Python\Python313\Scripts;%PATH%"
if exist "%LocalAppData%\Programs\Python\Python312-32\python.exe" set "PATH=%LocalAppData%\Programs\Python\Python312-32;%LocalAppData%\Programs\Python\Python312-32\Scripts;%PATH%"
exit /b 0

:find_python
set "PYTHON_EXE="
set "PYTHON_ARGS="
where py >nul 2>&1
if not errorlevel 1 (
  py -3 -c "import sys; raise SystemExit(0 if sys.version_info>=(3,10) else 1)" >nul 2>&1
  if not errorlevel 1 set "PYTHON_EXE=py"& set "PYTHON_ARGS=-3"
)
if not defined PYTHON_EXE if exist "%LocalAppData%\Programs\Python\Python312\python.exe" (
  "%LocalAppData%\Programs\Python\Python312\python.exe" -c "import sys; raise SystemExit(0 if sys.version_info>=(3,10) else 1)" >nul 2>&1
  if not errorlevel 1 set "PYTHON_EXE=%LocalAppData%\Programs\Python\Python312\python.exe"
)
if not defined PYTHON_EXE if exist "%LocalAppData%\Programs\Python\Python313\python.exe" (
  "%LocalAppData%\Programs\Python\Python313\python.exe" -c "import sys; raise SystemExit(0 if sys.version_info>=(3,10) else 1)" >nul 2>&1
  if not errorlevel 1 set "PYTHON_EXE=%LocalAppData%\Programs\Python\Python313\python.exe"
)
if not defined PYTHON_EXE if exist "%ProgramFiles%\Python312\python.exe" (
  "%ProgramFiles%\Python312\python.exe" -c "import sys; raise SystemExit(0 if sys.version_info>=(3,10) else 1)" >nul 2>&1
  if not errorlevel 1 set "PYTHON_EXE=%ProgramFiles%\Python312\python.exe"
)
if not defined PYTHON_EXE (
  where python >nul 2>&1
  if not errorlevel 1 (
    for /f "delims=" %%I in ('where python') do (
      echo %%I | find /i "WindowsApps" >nul
      if errorlevel 1 if not defined PYTHON_EXE (
        "%%I" -c "import sys; raise SystemExit(0 if sys.version_info>=(3,10) else 1)" >nul 2>&1
        if not errorlevel 1 set "PYTHON_EXE=%%I"
      )
    )
  )
)
if not defined PYTHON_EXE if exist "%LocalAppData%\Programs\Python\Python312-32\python.exe" (
  "%LocalAppData%\Programs\Python\Python312-32\python.exe" -c "import sys; raise SystemExit(0 if sys.version_info>=(3,10) else 1)" >nul 2>&1
  if not errorlevel 1 set "PYTHON_EXE=%LocalAppData%\Programs\Python\Python312-32\python.exe"
)
exit /b 0

:find_node
set "NODE_OK="
where node >nul 2>&1
if errorlevel 1 exit /b 0
where npm >nul 2>&1
if errorlevel 1 exit /b 0
for /f "delims=" %%V in ('node -v') do set "NODE_VER=%%V"
set "NODE_VER=%NODE_VER:v=%"
for /f "tokens=1 delims=." %%M in ("%NODE_VER%") do set "NODE_MAJOR=%%M"
if not defined NODE_MAJOR exit /b 0
if %NODE_MAJOR% GEQ 18 set "NODE_OK=1"
exit /b 0
