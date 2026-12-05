@echo off
REM ============================================================
REM Run.bat - Launch Lucky Patcher PC GUI
REM ============================================================
REM Usage:
REM   Run.bat            -> launch GUI
REM   Run.bat test       -> run pytest
REM   Run.bat cli ...    -> run CLI with args
REM   Run.bat e2e ...    -> run E2E test
REM
REM On a fresh machine with no .venv this script will try to create
REM one (uv, then python -m venv) and install requirements. If that
REM is not possible it falls back to the system Python so the GUI
REM still starts (as long as PyQt6 is importable there).
REM ============================================================

setlocal enableextensions
cd /d "%~dp0"

REM --- Locate a usable Python interpreter ---------------------
set "PYEXE="
where py >nul 2>&1 && set "PYEXE=py -3"
if not defined PYEXE (
    where python >nul 2>&1 && set "PYEXE=python"
)
if not defined PYEXE (
    echo [ERROR] No Python found on PATH.
    echo [INFO]  Install Python 3.11+ from https://www.python.org/downloads/
    echo         and tick "Add python.exe to PATH", then re-run Run.bat.
    pause
    exit /b 1
)

REM --- Ensure a .venv exists (bootstrap on first run) ---------
if not exist ".venv\Scripts\python.exe" (
    echo [*] No .venv found - creating one...
    where uv >nul 2>&1
    if not errorlevel 1 (
        uv venv --python 3.11 --seed
    ) else (
        %PYEXE% -m venv .venv
    )
    if not exist ".venv\Scripts\python.exe" (
        echo [WARN] Could not create .venv - falling back to system Python.
    ) else (
        echo [*] Installing requirements...
        ".venv\Scripts\python.exe" -m pip install --upgrade pip >nul 2>&1
        ".venv\Scripts\python.exe" -m pip install -r requirements.txt
    )
)

REM --- Pick the interpreter: venv if present, else system ---
set "RUNPY="
if exist ".venv\Scripts\python.exe" set "RUNPY=.venv\Scripts\python.exe"
if not defined RUNPY set "RUNPY=%PYEXE%"
if not defined RUNPY (
    echo [ERROR] No usable Python interpreter.
    pause
    exit /b 1
)

REM --- Route by argument --------------------------------------
if "%~1"==""    goto :run_gui
if /i "%~1"=="gui"  goto :run_gui
if /i "%~1"=="test" goto :run_test
if /i "%~1"=="cli"  goto :run_cli
if /i "%~1"=="e2e"  goto :run_e2e

echo Usage:
echo   Run.bat           Launch GUI
echo   Run.bat test      Run pytest
echo   Run.bat cli ...   Run CLI with args
echo   Run.bat e2e ...   Run E2E test
exit /b 1

REM ============================================================
:run_gui
echo [*] Launching Lucky Patcher PC GUI...
%RUNPY% src\run_gui.py
set "EXIT_CODE=%ERRORLEVEL%"
echo.
echo [i] GUI exited with code %EXIT_CODE%
pause
exit /b %EXIT_CODE%

REM ============================================================
:run_test
echo [*] Running tests...
%RUNPY% -m pytest --cov=src --cov-report=term-missing
set "EXIT_CODE=%ERRORLEVEL%"
pause
exit /b %EXIT_CODE%

REM ============================================================
:run_cli
shift
echo [*] Running CLI: %RUNPY% src\main.py %*
%RUNPY% src\main.py %*
set "EXIT_CODE=%ERRORLEVEL%"
pause
exit /b %EXIT_CODE%

REM ============================================================
:run_e2e
shift
echo [*] Running E2E: %RUNPY% tools\scripts\e2e_test.py %*
%RUNPY% tools\scripts\e2e_test.py %*
set "EXIT_CODE=%ERRORLEVEL%"
pause
exit /b %EXIT_CODE%