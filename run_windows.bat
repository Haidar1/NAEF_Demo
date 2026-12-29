@echo off
cd /d "%~dp0"
if not exist .venv py -m venv .venv || goto :fail
call .venv\Scripts\activate.bat
pip install -e . || goto :fail
echo Open http://127.0.0.1:8000 when the server says it is running.
set NAEF_OPEN=1
naef start
pause
exit /b
:fail
echo Setup failed. Check that Python 3.10 or newer is installed.
pause
