@echo off
setlocal enabledelayedexpansion

REM =========================================================================
REM LuckyPatcher-PC — Create Release
REM =========================================================================
REM Usage:
REM   Create-Release.cmd [version]
REM
REM If no version is passed, it is read from src/core/version.py (single source
REM of truth). The script creates an annotated tag v<version>, pushes it, and
REM creates a GitHub release using the changelog section as release notes
REM (via the `gh` CLI, if installed).
REM =========================================================================

cd /d "%~dp0.."

set "VERSION_FILE=src/core\version.py"
set "CHANGELOG=CHANGELOG.md"
set "NOTES_FILE=%TEMP%\lp-release-notes-%RANDOM%.md"

:: ------------------------------------------------------------------
:: Determine version
:: ------------------------------------------------------------------
if "%~1"=="" (
    for /f "usebackq tokens=1,2,* delims== " %%a in ("%VERSION_FILE%") do (
        if "%%a"=="VERSION" (
            set "VER=%%b"
            set "VER=!VER:"=!"
        )
    )
) else (
    set "VER=%~1"
)

if not defined VER (
    echo ERROR: could not determine version from %VERSION_FILE%
    exit /b 1
)

set "TAG=v%VER%"

echo [Create-Release] version=%VER% tag=%TAG%

:: ------------------------------------------------------------------
:: Guard: tag must not already exist
:: ------------------------------------------------------------------
git rev-parse --verify --quiet "refs/tags/%TAG%" >nul 2>&1
if %errorlevel% equ 0 (
    echo ERROR: tag %TAG% already exists locally.
    exit /b 1
)

:: ------------------------------------------------------------------
:: Working-tree sanity (warn only — direct commits to main are the norm here)
:: ------------------------------------------------------------------
git status --porcelain | findstr /r /c:"^ M" /c:"^??">nul 2>&1
if %errorlevel% equ 0 (
    echo WARNING: working tree has uncommitted changes.
)

:: ------------------------------------------------------------------
:: Create annotated tag + push
:: ------------------------------------------------------------------
git tag -a "%TAG%" -m "Release %TAG%"
if %errorlevel% neq 0 (
    echo ERROR: failed to create tag %TAG%
    exit /b %errorlevel%
)

git push origin "%TAG%"
if %errorlevel% neq 0 (
    echo ERROR: failed to push tag %TAG%
    exit /b %errorlevel%
)

echo [Create-Release] tag %TAG% pushed.

:: ------------------------------------------------------------------
:: Extract changelog section for this version into release notes
:: ------------------------------------------------------------------
powershell -NoProfile -Command ^
  "$c = Get-Content '%CHANGELOG%' -Raw; " ^
  "if ($c -match '(?ms)^##\ %VER%[^\r\n]*\r?\n(.*?)(?=\r?\n## |\Z)') " ^
  "{ Set-Content -Path '%NOTES_FILE%' -Value $matches[1].Trim() -Encoding UTF8 } " ^
  "else { Write-Output 'CHANGELOG section not found; using empty notes'; }"
if exist "%NOTES_FILE%" (
    echo [Create-Release] release notes extracted to %NOTES_FILE%
) else (
    type nul > "%NOTES_FILE%"
)

:: ------------------------------------------------------------------
:: Create GitHub release via gh (falls back gracefully if gh missing)
:: ------------------------------------------------------------------
where gh >nul 2>&1
if %errorlevel% equ 0 (
    echo [Create-Release] creating GitHub release %TAG% ...
    gh release create "%TAG%" ^
        --title "Release %TAG%" ^
        --notes-file "%NOTES_FILE%" ^
        --generate-notes >nul 2>&1
    if %errorlevel% equ 0 (
        echo [Create-Release] GitHub release %TAG% created.
    ) else (
        echo WARNING: gh release create failed; tag %TAG% pushed. Create release manually on GitHub.
    )
) else (
    echo NOTE: gh CLI not found; tag %TAG% pushed. Create the release manually on GitHub.
)

:: ------------------------------------------------------------------
:: Cleanup + done
:: ------------------------------------------------------------------
if exist "%NOTES_FILE%" del "%NOTES_FILE%" >nul 2>&1
echo [Create-Release] done.
echo Open: https://github.com/VuJohn123/LuckyPatcher-PC/releases/tag/%TAG%

endlocal
exit /b 0
