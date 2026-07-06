@echo off
REM Launches the backend and frontend together, each in its own window.
REM This is the easiest way to run the full app for a demo.

echo Launching Kisan Mitra - backend + frontend...
echo.

start "Kisan Mitra - Backend"  cmd /k "%~dp0run-backend.bat"
start "Kisan Mitra - Frontend" cmd /k "%~dp0run-frontend.bat"

echo   Backend:  http://localhost:8080
echo   Frontend: http://localhost:5173   -- open this one in your browser
echo.
echo Two windows have opened - close them to stop the servers.
timeout /t 8 >nul
