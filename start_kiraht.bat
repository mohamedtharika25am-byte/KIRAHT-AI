@echo off
title KIRAHT AI — Smart Launcher
cd /d "%~dp0"

echo [KIRAHT AI] Cleaning up duplicate or stale processes...
powershell -NoProfile -Command "Get-CimInstance Win32_Process -Filter \"Name='python.exe' AND CommandLine LIKE '%%floating_orb.py%%'\" | ForEach-Object { Stop-Process -Id $_.ProcessId -Force }" >nul 2>&1
powershell -NoProfile -Command "$c = Get-NetTCPConnection -LocalPort 8000 -State Listen -ErrorAction SilentlyContinue; if ($c) { Stop-Process -Id $c.OwningProcess -Force -ErrorAction SilentlyContinue }" >nul 2>&1

timeout /t 1 /nobreak >nul
echo [KIRAHT AI] Starting Web HUD + Single-Instance Dynamic Island...
python main.py --web
pause
