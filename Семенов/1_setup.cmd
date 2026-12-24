@echo off
setlocal
cd /d "%~dp0"
chcp 65001 >nul
set PYTHONUTF8=1
set PYTHONDONTWRITEBYTECODE=1
if not exist ".venv\Scripts\python.exe" python -m venv .venv
if not exist ".venv\Scripts\python.exe" exit /b 1
".venv\Scripts\python.exe" -m pip install -r "Исходный код\requirements.txt"
set "RC=%errorlevel%"
if not "%RC%"=="0" echo Error %RC%. See README.txt.
if not defined PRACTICE_BATCH pause
exit /b %RC%
