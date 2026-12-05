@echo off
REM ============================================================
REM StartVenv.cmd - create/activate the project .venv and open
REM a shell in it. Double-clicking this on a fresh machine will
REM bootstrap the environment (same logic as Run.bat) and leave
REM you in an activated prompt so you can run commands manually.
REM ============================================================
setlocal
cd /d "%~dp0"

if not exist ".venv\Scripts\activate.bat" (
    echo [*] No .venv found - creating one...
    where uv >nul 2>&1
    if not errorlevel 1 (
        uv venv --python 3.11 --seed
    ) else (
        py -3 -m venv .venv 2>nul || python -m venv .venv
    )
)

if exist ".venv\Scripts\activate.bat" (
    call ".venv\Scripts\activate.bat"
    echo [*] .venv activated. Run "python src\run_gui.py" to start the GUI.
) else (
    echo [ERROR] Could not create .venv. Install Python 3.11+ and re-run.
)
endlocal