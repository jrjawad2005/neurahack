@echo off
rem Double-click me: runs every automated test plus the validation report
cd /d "%~dp0"
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0start.ps1" -Mode test
pause
