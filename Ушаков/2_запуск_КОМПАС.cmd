@echo off
chcp 65001 >nul
setlocal
cd /d "%~dp0"
set PYTHONUTF8=1
set "KOMPAS_MOCK="
python -B "Исходный код\scripts\verify_models.py"
if not errorlevel 1 python -B "Исходный код\scripts\build_ibeam_2d.py"
if not errorlevel 1 python -B "Исходный код\scripts\build_ibeam_3d.py"
set "rc=%errorlevel%"
if not defined PRACTICE_BATCH pause
exit /b %rc%
