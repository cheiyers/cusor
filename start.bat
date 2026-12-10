@echo off
setlocal
cd /d %~dp0

echo [1/4] Install backend deps...
python -m pip install -r backend\requirements.txt
if errorlevel 1 goto :error

echo [2/4] Build frontend...
cd frontend
call npm install
if errorlevel 1 goto :error
call npm run build
if errorlevel 1 goto :error
cd ..

set HOST=0.0.0.0
set PORT=8000
echo [3/4] Start server http://%HOST%:%PORT%
echo LAN URL: http://YOUR_PC_IP:%PORT%
echo Accounts: admin/admin123  clerk/clerk123  viewer/viewer123
echo [4/4] Press Ctrl+C to stop

cd backend
set PYTHONPATH=.
python -m uvicorn app.main:app --host %HOST% --port %PORT%
goto :eof

:error
echo Startup failed.
exit /b 1
