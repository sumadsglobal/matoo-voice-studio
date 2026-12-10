@echo off
setlocal
cd /d "%~dp0"

if not exist ".venv\Scripts\python.exe" (
    echo Setting up Python virtual environment for first run...
    python -m venv .venv
    ".venv\Scripts\pip.exe" install -r requirements.txt
)

if "%~1"=="" (
    ".venv\Scripts\python.exe" generate_voiceover.py script.txt
) else (
    ".venv\Scripts\python.exe" generate_voiceover.py %*
)

echo.
pause

