@echo off
setlocal EnableDelayedExpansion
title FindTrack AI - Installer

rem =====================================================================
rem FindTrack AI - local installer (Windows)
rem Steps: python check -> hardware detection -> venv -> PyTorch (GPU-aware)
rem        -> dependencies -> .env -> database -> Apache config -> health
rem Every failure stops the installer with an explanation. Nothing is
rem silently ignored.
rem =====================================================================

set "ROOT=%~dp0.."
pushd "%ROOT%" >nul
for %%I in ("%ROOT%") do set "ROOT=%%~fI"

rem XAMPP folder can be overridden:  install.bat D:\xampp
set "XAMPP=%~1"
if "%XAMPP%"=="" set "XAMPP=C:\xampp"

echo ============================================================
echo  FindTrack AI installer
echo  Project : %ROOT%
echo  XAMPP   : %XAMPP%
echo ============================================================
echo.

rem ---------- 1. check Python ----------
set "PYCMD="
py -3.11 --version >nul 2>&1 && set "PYCMD=py -3.11"
if not defined PYCMD py -3.12 --version >nul 2>&1 && set "PYCMD=py -3.12"
if not defined PYCMD python --version >nul 2>&1 && set "PYCMD=python"
if not defined PYCMD (
    echo [FAIL] Python not found in PATH.
    echo        Install Python 3.11 or 3.12 from https://www.python.org/downloads/
    echo        and tick "Add python.exe to PATH" during setup.
    goto :fail
)
for /f "tokens=*" %%V in ('%PYCMD% --version 2^>^&1') do echo [OK] %%V found
%PYCMD% -c "import sys; sys.exit(0 if sys.version_info >= (3,10) else 1)" || (
    echo [FAIL] Python 3.10+ is required. Uninstall old Python or adjust PATH.
    goto :fail
)

rem ---------- 2. hardware detection FIRST (never install blind) ----------
echo.
echo [2/9] Detecting hardware (GPU, VRAM, driver, RAM, disks)...
%PYCMD% "%ROOT%\scripts\detect_system.py"
if errorlevel 1 (
    echo [FAIL] Hardware detection crashed - see message above.
    goto :fail
)

rem ---------- 3. check XAMPP ----------
echo.
echo [3/9] Checking XAMPP...
if not exist "%XAMPP%\apache\bin\httpd.exe" (
    echo [FAIL] XAMPP not found at %XAMPP%
    echo        Install XAMPP with PHP 8.x from https://www.apachefriends.org
    echo        or re-run: install.bat ^<xampp-folder^>
    goto :fail
)
echo [OK] XAMPP found at %XAMPP%

rem ---------- 4. create virtual environment ----------
echo.
echo [4/9] Creating Python virtual environment...
if not exist "%ROOT%\python-ai\venv\Scripts\python.exe" (
    %PYCMD% -m venv "%ROOT%\python-ai\venv" || (
        echo [FAIL] venv creation failed.
        goto :fail
    )
)
set "VPY=%ROOT%\python-ai\venv\Scripts\python.exe"
"%VPY%" -m pip install --upgrade pip -q || (
    echo [FAIL] pip upgrade failed - check your internet connection.
    goto :fail
)
echo [OK] venv ready

rem ---------- 5. install correct PyTorch build for THIS hardware ----------
echo.
echo [5/9] Selecting the PyTorch build that matches the detected GPU...
set "TORCH_INDEX=https://download.pytorch.org/whl/cpu"
set "TORCH_LABEL=CPU"
for /f "usebackq tokens=1,* delims==" %%A in (`"%VPY%" "%ROOT%\scripts\decide_torch.py"`) do (
    if "%%A"=="TORCH_INDEX" set "TORCH_INDEX=%%B"
    if "%%A"=="TORCH_LABEL" set "TORCH_LABEL=%%B"
)
echo       Installing PyTorch for: %TORCH_LABEL%  (index %TORCH_INDEX%)
echo       This downloads 200-900 MB depending on the build - please wait...
"%VPY%" -m pip install torch torchvision --index-url "%TORCH_INDEX%" -q || (
    echo [FAIL] PyTorch installation failed.
    echo        Check the URL and your connection, or read documentation\TROUBLESHOOTING.md
    goto :fail
)

rem ---------- 6. remaining dependencies ----------
echo.
echo [6/9] Installing FastAPI, OpenCV, YOLO, Telegram bot dependencies...
"%VPY%" -m pip install -r "%ROOT%\python-ai\requirements.txt" -q || (
    echo [FAIL] python-ai dependencies failed - see the pip output above.
    goto :fail
)
"%VPY%" -m pip install -r "%ROOT%\telegram-bot\requirements.txt" -q || (
    echo [FAIL] telegram-bot dependencies failed.
    goto :fail
)
echo [OK] dependencies installed

rem ---------- 7. verify CUDA availability honestly ----------
echo.
echo [7/9] Verifying PyTorch CUDA availability (automatic CPU fallback)...
"%VPY%" -c "import torch; print('torch', torch.__version__); print('CUDA_AVAILABLE=' + str(torch.cuda.is_available())); print('DEVICE=' + (torch.cuda.get_device_name(0) if torch.cuda.is_available() else 'cpu'))"
if errorlevel 1 (
    echo [FAIL] torch import failed inside the venv.
    goto :fail
)
"%VPY%" -c "import sys; sys.exit(0 if __import__('torch').cuda.is_available() else 1)" && (
    echo [OK] GPU inference enabled
) || (
    echo [WARN] CUDA NOT available - the AI service will run on CPU. This is
    echo        functional but slower. Usually caused by an old NVIDIA driver
    echo        ^(update from https://www.nvidia.com/drivers^) or a non-NVIDIA GPU.
)

rem ffmpeg (optional - OpenCV bundles FFmpeg libraries internally)
where ffmpeg >nul 2>&1 && (
    echo [OK] ffmpeg found on PATH
) || (
    echo [INFO] Standalone ffmpeg not on PATH. OpenCV already bundles FFmpeg
    echo        libraries, so the pipeline works. To add the CLI tool:
    echo        winget install Gyan.FFmpeg   ^(official Gyan builds^)
)

rem ---------- 8. .env + storage dirs + database ----------
echo.
echo [8/9] Preparing configuration, storage and database...
for %%D in (
    "storage\private\cases" "storage\private\sightings" "storage\private\ai_crops"
    "storage\private\ai_index" "storage\sightings" "storage\temporary\uploads"
    "storage\temporary\jobs" "storage\logs\pids" "models\yolo" "models\dinov2"
) do if not exist "%ROOT%\%%~D" mkdir "%ROOT%\%%~D"
echo [OK] storage/model directories present

%PYCMD% "%ROOT%\scripts\gen_env.py"
if errorlevel 1 goto :fail

if not exist "%ROOT%\storage\logs\ai.log" type nul > "%ROOT%\storage\logs\ai.log"

echo       Importing the database schema (findtrack)...
%PYCMD% "%ROOT%\scripts\db_setup.py" --with-demo
if errorlevel 1 (
    echo [FAIL] Database setup failed - is MySQL running in XAMPP?
    goto :fail
)

rem ---------- 9. Apache configuration ----------
echo.
echo [9/9] Installing the Apache configuration...
%PYCMD% "%ROOT%\scripts\install_apache_config.py" --xampp "%XAMPP%"
if errorlevel 1 (
    echo [WARN] Apache config could not be validated automatically. The site can
    echo        still run from the XAMPP htdocs if you copy website\ there, but
    echo        prefer fixing the include: documentation\INSTALLATION.md section 6.
)

rem ---------- health summary ----------
echo.
%PYCMD% "%ROOT%\scripts\health_check.py" --warn-only

echo.
echo ============================================================
echo  INSTALLATION FINISHED
echo  Next steps:
echo   1. Edit C:\FindTrackAI\config\.env  (set TELEGRAM_BOT_TOKEN)
echo   2. Run scripts\start.bat
echo   3. Open http://localhost   (admin / Admin@12345)
echo   4. For phone access: scripts\cloudflare_quick_tunnel.bat
echo ============================================================
popd >nul
endlocal
exit /b 0

:fail
echo.
echo [INSTALLATION FAILED] Fix the problem above and re-run install.bat.
echo See documentation\TROUBLESHOOTING.md and documentation\INSTALLATION.md
popd >nul
endlocal
exit /b 1
