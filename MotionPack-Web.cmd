@echo off
setlocal
cd /d "%~dp0"
if not exist node_modules\vite\bin\vite.js (
  call npm ci --ignore-scripts --no-audit --no-fund
  if errorlevel 1 goto failed
)
call node node_modules\vite\bin\vite.js build web
if errorlevel 1 goto failed
python motionpack_web.py
if not errorlevel 1 exit /b
:failed
pause
