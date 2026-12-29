@echo off
setlocal
title FindTrack AI - Health check
rem =====================================================================
rem Checks: Apache, MySQL, FastAPI AI service, GPU/CUDA availability,
rem Telegram bot, storage availability. The real logic lives in
rem scripts\health_check.py (kept in sync with the AI service).
rem =====================================================================

set "ROOT=%~dp0.."
pushd "%ROOT%" >nul
for %%I in ("%ROOT%") do set "ROOT=%%~fI"
set "VPY=%ROOT%\python-ai\venv\Scripts\python.exe"

if not exist "%VPY%" (
    echo [FAIL] venv missing - run scripts\install.bat first.
    popd >nul
    exit /b 1
)

"%VPY%" "%ROOT%\scripts\health_check.py"
set "CODE=%ERRORLEVEL%"

echo.
echo Hardware details (full report): run  python "%ROOT%\scripts\detect_system.py"
popd >nul
endlocal & exit /b %CODE%
