@echo off
setlocal EnableDelayedExpansion
cd /d "%~dp0"

echo ============================================
echo   Kisan Mitra - Streamlit fallback UI
echo ============================================

REM --- Ensure GEMINI_API_KEY is available (env -> .env GEMINI -> .env GOOGLE) --
if not defined GEMINI_API_KEY (
  if exist ".env" (
    for /f "usebackq tokens=1,* delims==" %%A in (".env") do (
      if /i "%%A"=="GEMINI_API_KEY" set "GEMINI_API_KEY=%%B"
      if /i "%%A"=="GOOGLE_API_KEY" if not defined GEMINI_API_KEY set "GEMINI_API_KEY=%%B"
    )
  )
)

if not defined GEMINI_API_KEY (
  echo [ERROR] GEMINI_API_KEY is not set and was not found in .env
  echo         Set it first:  set GEMINI_API_KEY=your-key-here
  echo.
  pause
  exit /b 1
)
echo [OK] GEMINI_API_KEY loaded.

REM --- Install dependencies on first run ------------------------------------
python -c "import streamlit, google.genai" 1>nul 2>nul
if errorlevel 1 (
  echo Installing dependencies - first run...
  python -m pip install -r requirements.txt
)

echo.
echo Starting Streamlit at http://localhost:8501
echo Press Ctrl+C to stop.
echo.
python -m streamlit run app.py

endlocal
