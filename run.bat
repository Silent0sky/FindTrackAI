@echo off
title FindTrack AI
cd /d "%~dp0"

where python >nul 2>nul
if errorlevel 1 (
    echo [ERROR] Python was not found on PATH.
    echo         Install Python 3.10+ from https://www.python.org/downloads/
    echo         and tick "Add Python to PATH" during installation.
    pause
    exit /b 1
)
python app.py
if errorlevel 1 pause
