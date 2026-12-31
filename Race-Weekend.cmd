@echo off
setlocal
title PitWall AI - Race weekend
cd /d "%~dp0" || exit /b 1
set "OMP_NUM_THREADS=1"
set "OPENBLAS_NUM_THREADS=1"
if not exist ".venv\Scripts\python.exe" (
  uv sync --locked || goto failed
)
if not exist "frontend\dist\index.html" (
  if not exist "frontend\node_modules\.bin\vite.cmd" call npm --prefix frontend ci || goto failed
  call npm --prefix frontend run build || goto failed
)
echo Keep this window open while watching. Press Ctrl+C to stop.
".venv\Scripts\python.exe" -u -m pitwall.weekend %*
if errorlevel 1 goto failed
exit /b 0
:failed
echo PitWall could not start. See the messages above.
pause
exit /b 1
