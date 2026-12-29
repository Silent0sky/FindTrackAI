@echo off
REM ============================================================
REM  FindTrack AI - Windows launcher
REM  1. Checks Python availability
REM  2. Activates the virtual environment if present and creates one
REM     and installs requirements on first run
REM  3. Starts the Flask server
REM  4. Prints the local URL and helpful error hints
REM ============================================================
title FindTrack AI
cd /d "%~dp0"

echo ==============================================
echo   FindTrack AI - Missing Person Detection
echo ==============================================

REM ---- 1. Python check ----
where python >nul 2>nul
if errorlevel 1 (
    echo [ERROR] Python was not found on PATH.
    echo         Install Python 3.10+ from https://www.python.org/downloads/
    echo         and tick "Add Python to PATH" during installation.
    pause
    exit /b 1
)
python --version

REM ---- 2. Virtual environment ----
if exist venv\Scripts\activate.bat (
    echo [OK] Using existing virtual environment.
    call venv\Scripts\activate.bat
) else (
    echo [SETUP] Creating virtual environment - first run only...
    python -m venv venv || goto :error
    call venv\Scripts\activate.bat
    echo [SETUP] Installing dependencies - this can take several minutes...
    pip install torch torchvision --index-url https://download.pytorch.org/whl/cpu
    pip install -r requirements.txt || goto :error
)

REM ---- 3. Model weights check ----
if not exist models\yolov8n.pt (
    echo [WARN] models\yolov8n.pt is missing - YOLO detection will be unavailable.
    echo        Download it per models\README.md or run scripts\download_models.py.
)
if not exist models\dinov2_vits14_pretrain.pth (
    echo [WARN] DINOv2 weights missing - visual matching will be unavailable
    echo        until you run scripts\download_models.py.
)

REM ---- 4. Start server ----
echo.
echo ==============================================
echo   Starting server...
echo   Open:  http://127.0.0.1:5000
echo   Stop:  close this window or press Ctrl+C
echo ==============================================
python app.py
goto :eof

:error
echo.
echo [ERROR] Setup failed. Common fixes:
echo   - Run this file as a normal user, not admin
echo   - Check your internet connection for the first install
echo   - See README.md section "Troubleshooting"
pause
exit /b 1
