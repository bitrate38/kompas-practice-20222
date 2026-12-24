@echo off
chcp 65001 >nul
setlocal
cd /d "%~dp0"
set PYTHONUTF8=1
python -B -m unittest discover -s "Исходный код" -v
if errorlevel 1 (
    if not defined PRACTICE_BATCH pause
    exit /b 1
)
python -B "Исходный код\plate_builder.py" --kompas %*
set "rc=%errorlevel%"
if not defined PRACTICE_BATCH pause
exit /b %rc%
