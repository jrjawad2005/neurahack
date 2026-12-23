@echo off
rem Double-click me: sets up (first time only) and runs the platform, then opens http://localhost:8000
cd /d "%~dp0"
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0start.ps1" %*
pause
