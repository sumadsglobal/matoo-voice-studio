@echo off
setlocal
cd /d "%~dp0"

if not exist ".venv\Scripts\python.exe" (
    echo Setting up Python virtual environment...
    python -m venv .venv
    ".venv\Scripts\pip.exe" install -r requirements.txt
)

".venv\Scripts\python.exe" generate_voiceover.py --list-voices
echo.
pause

