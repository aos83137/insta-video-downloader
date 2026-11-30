@echo off
cd /d "%~dp0"
if exist ".venv\Scripts\pythonw.exe" (
    start "" ".venv\Scripts\pythonw.exe" "insta_downloader.py"
) else (
    echo Virtual environment (.venv) was not found.
    pause
)

