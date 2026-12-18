@echo off
REM One-time setup on Windows 11. Uses the newest Python installed (through the "py" launcher),
REM so it does not matter which python.exe comes first in PATH (for example Laragon's).
cd /d "%~dp0"
set PY=python
where py >nul 2>nul && set PY=py -3
echo Using this Python:
%PY% --version || (echo Python is not installed & pause & exit /b 1)
if exist .venv rmdir /s /q .venv
%PY% -m venv .venv || (echo Could not create the virtual environment & pause & exit /b 1)
call .venv\Scripts\activate.bat
echo Virtual environment uses:
python --version
python -m pip install --upgrade pip
pip install -r requirements.txt || (echo Package installation failed & pause & exit /b 1)
if not exist .env copy .env.example .env
echo.
echo Setup finished. Next: run  check-sources.bat  to test the internet data sources, then  start.bat
pause
