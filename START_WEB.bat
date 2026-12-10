@echo off
setlocal
cd /d "%~dp0"

if not exist ".venv\Scripts\python.exe" (
    echo Setting up Python virtual environment for first run...
    python -m venv .venv
    ".venv\Scripts\pip.exe" install -r requirements.txt
)

echo.
echo ============================================================
echo   Matoo Voice Studio Web App
echo   Opening http://localhost:8000 in your browser...
echo   Keep this window open while using the app (Ctrl+C to stop)
echo ============================================================
echo.

start "" "http://localhost:8000"
".venv\Scripts\python.exe" -m uvicorn web_app:app --host 127.0.0.1 --port 8000
pause

