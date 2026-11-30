@echo off
cd /d "%~dp0"
if exist ".venv\Scripts\pythonw.exe" (
    start "" ".venv\Scripts\pythonw.exe" "insta_downloader.py"
) else (
    echo 가상환경(.venv)을 찾을 수 없습니다.
    pause
)

