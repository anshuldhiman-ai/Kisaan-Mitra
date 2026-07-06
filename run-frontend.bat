@echo off
cd /d "%~dp0frontend"

echo ============================================
echo   Kisan Mitra - Frontend ^(React + Vite^)
echo ============================================

REM --- Install dependencies on first run ------------------------------------
if not exist "node_modules" (
  echo Installing frontend dependencies - first run, may take a minute...
  call npm install
  if errorlevel 1 (
    echo [ERROR] npm install failed. Is Node.js installed?
    pause
    exit /b 1
  )
)

echo.
echo Starting frontend at http://localhost:5173
echo Make sure the backend is running too - run-backend.bat
echo Press Ctrl+C to stop.
echo.
call npm run dev
