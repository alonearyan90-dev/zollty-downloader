@echo off
title Zollty Downloader (Phone + PC Mode)
cd /d "%~dp0"

if not exist ".venv\Scripts\python.exe" (
    echo [Zollty Downloader] Virtual environment not found. Setting up...
    python -m venv .venv
    .venv\Scripts\python.exe -m pip install -r requirements.txt
)

set HOST=0.0.0.0
set PORT=5000
echo.
echo ===================================================
echo   Zollty Downloader - Phone + PC Wi-Fi Mode
echo ===================================================
echo   PC Link    : http://127.0.0.1:5000
echo   Phone Link : Look for your Wi-Fi IPv4 address below:
echo.
powershell -NoProfile -Command "Get-NetIPAddress -AddressFamily IPv4 | Where-Object { $_.InterfaceAlias -notmatch 'Loopback' -and $_.IPAddress -notlike '169.254.*' } | ForEach-Object { Write-Host ('   http://' + $_.IPAddress + ':5000  (' + $_.InterfaceAlias + ')') }"
echo.
echo   Keep PC and Phone on the same Wi-Fi.
echo   Press Ctrl+C to stop.
echo ===================================================
echo.
.venv\Scripts\python.exe app.py
pause
