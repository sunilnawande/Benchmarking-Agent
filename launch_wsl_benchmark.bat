@echo off
wsl.exe --cd "%~dp0" -- bash -ilc "./run_agent.sh %*"
if errorlevel 1 pause
