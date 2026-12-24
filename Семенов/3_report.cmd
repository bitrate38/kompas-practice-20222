@echo off
setlocal
cd /d "%~dp0"
chcp 65001 >nul
set PYTHONUTF8=1
set PYTHONDONTWRITEBYTECODE=1
.venv\Scripts\python.exe "Исходный код\fill_report.py"
set "RC=%errorlevel%"
if not "%RC%"=="0" echo Error %RC%. See README.txt.
if not defined PRACTICE_BATCH pause
exit /b %RC%
