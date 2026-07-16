@echo off
cd /d "%~dp0"
powershell -ExecutionPolicy Bypass -File ".\scripts\restart-local.ps1"
pause
