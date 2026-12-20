@echo off
setlocal
cd /d "%~dp0Project_SemHaj_Web"
set PORT=5057
if not exist ".venv\Scripts\python.exe" (
  call run.bat
  exit /b
)
".venv\Scripts\python.exe" main.py
if errorlevel 1 pause
