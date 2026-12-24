@echo off
setlocal
cd /d "%~dp0"
chcp 65001 >nul
set PYTHONUTF8=1
set PYTHONDONTWRITEBYTECODE=1
set "PY=.venv\Scripts\python.exe"
if not exist "%PY%" set "PY=..\..\.venv\Scripts\python.exe"
if not exist "%PY%" (
 echo Run 1_setup.cmd first.
 pause
 exit /b 1
)
"%PY%" -m unittest discover -s "Исходный код" -p test_beam.py
if not errorlevel 1 "%PY%" "Исходный код\run.py"
set "RC=%errorlevel%"
if not "%RC%"=="0" echo Error %RC%. See README.txt.
if not defined PRACTICE_BATCH pause
exit /b %RC%
