@echo off
setlocal EnableDelayedExpansion
cd /d "%~dp0backend"

echo ============================================
echo   Kisan Mitra - Backend ^(FastAPI^)
echo ============================================

REM --- Ensure GEMINI_API_KEY is available -----------------------------------
REM Priority: already-set env var  ->  .env GEMINI_API_KEY  ->  .env GOOGLE_API_KEY
if not defined GEMINI_API_KEY (
  if exist "%~dp0.env" (
    for /f "usebackq tokens=1,* delims==" %%A in ("%~dp0.env") do (
      if /i "%%A"=="GEMINI_API_KEY" set "GEMINI_API_KEY=%%B"
      if /i "%%A"=="GOOGLE_API_KEY" if not defined GEMINI_API_KEY set "GEMINI_API_KEY=%%B"
    )
  )
)

if not defined GEMINI_API_KEY (
  echo [ERROR] GEMINI_API_KEY is not set and was not found in .env
  echo         Set it first, for example:
  echo             set GEMINI_API_KEY=your-key-here
  echo         or add a line to the .env file in the project root.
  echo.
  pause
  exit /b 1
)
echo [OK] GEMINI_API_KEY loaded.

REM --- Install dependencies on first run ------------------------------------
python -c "import fastapi, uvicorn, google.genai" 1>nul 2>nul
if errorlevel 1 (
  echo Installing backend dependencies - first run...
  python -m pip install -r requirements.txt
  if errorlevel 1 (
    echo [ERROR] Dependency install failed. See messages above.
    pause
    exit /b 1
  )
)

echo.
echo Starting backend at http://localhost:8080   -- health check: /api/health
echo Press Ctrl+C to stop.
echo.
python -m uvicorn api:app --reload --port 8080

endlocal
