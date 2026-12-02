@echo off
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0Play-With-Codex.ps1" %*
if errorlevel 1 pause
