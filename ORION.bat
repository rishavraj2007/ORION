@echo off
cd /d "%~dp0"
if not exist ".venv\ready.txt" (
    call setup.bat
    exit /b
)
start "" ".venv\Scripts\pythonw.exe" buddy.py
