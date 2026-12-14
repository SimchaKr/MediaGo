@echo off
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0Install-MediaGo.ps1"
if errorlevel 1 echo MediaGo setup did not finish.
pause
