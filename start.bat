@echo off
title Zollty Downloader
cd /d "%~dp0"

if not exist ".venv\Scripts\python.exe" (
    echo [Zollty Downloader] Virtual environment not found. Setting up...
    python -m venv .venv
    .venv\Scripts\python.exe -m pip install -r requirements.txt
)

echo [Zollty Downloader] Starting local server at http://127.0.0.1:5000 ...
start "" /b cmd /c "timeout /t 2 /nobreak >nul & start http://127.0.0.1:5000"
.venv\Scripts\python.exe app.py
pause
