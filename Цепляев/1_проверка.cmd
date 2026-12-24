@echo off
chcp 65001 >nul
setlocal
cd /d "%~dp0"
set PYTHONUTF8=1
python -B "Исходный код\build_flange.py" --check
set "rc=%errorlevel%"
if not defined PRACTICE_BATCH pause
exit /b %rc%
