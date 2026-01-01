@echo off
rem Clean ASCII batch to avoid encoding issues
cd /d "%~dp0"

rem pick python launcher
set "PYEXE="
where py >nul 2>nul && set "PYEXE=py"
if "%PYEXE%"=="" where python >nul 2>nul && set "PYEXE=python"
if "%PYEXE%"=="" (
  echo [ERROR] Python not found. Please install Python 3.10+ and add to PATH.
  echo Press any key to exit...
  pause >nul
  exit /b
)

rem create venv if missing
if not exist ".venv\Scripts\python.exe" (
  echo [INFO] Creating virtual environment...
  %PYEXE% -m venv .venv
)

set "VENV_PY=.venv\Scripts\python.exe"

echo [INFO] Installing dependencies...
call %VENV_PY% -m pip install -r requirements.txt

echo [INFO] Installing Playwright Chromium (skip if already)...
call %VENV_PY% -m playwright install chromium

echo [INFO] Running main.py ...
call %VENV_PY% main.py

echo.
echo [INFO] Done. Press any key to exit.
pause >nul
