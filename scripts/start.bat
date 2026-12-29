@echo off
setlocal EnableDelayedExpansion
title FindTrack AI - Start services

rem =====================================================================
rem Starts ONLY FindTrack AI services and records their PIDs so stop.bat
rem can stop exactly what this script started - nothing else.
rem =====================================================================

set "ROOT=%~dp0.."
pushd "%ROOT%" >nul
for %%I in ("%ROOT%") do set "ROOT=%%~fI"
set "XAMPP=%~1"
if "%XAMPP%"=="" set "XAMPP=C:\xampp"
set "PIDS=%ROOT%\storage\logs\pids"
set "VPY=%ROOT%\python-ai\venv\Scripts\python.exe"

if not exist "%PIDS%" mkdir "%PIDS%"

if not exist "%VPY%" (
    echo [FAIL] The virtual environment is missing. Run scripts\install.bat first.
    goto :fail
)

rem ---------- 1. Apache ----------
echo [1/5] Apache...
powershell -NoProfile -Command "(Test-NetConnection -ComputerName 127.0.0.1 -Port 80 -WarningAction SilentlyContinue).TcpTestSucceeded" | findstr /i "True" >nul
if !errorlevel! == 0 (
    echo [OK] Apache already listening on port 80
) else (
    if exist "%XAMPP%\apache\bin\httpd.exe" (
        "%XAMPP%\apache\bin\httpd.exe" -k start
        if errorlevel 1 (
            echo [FAIL] Apache failed to start - run "%XAMPP%\apache\bin\httpd.exe" -t to test config
        ) else (
            echo Started Apache from %XAMPP% > "%PIDS%\apache.started"
            echo [OK] Apache started
        )
    ) else (
        echo [WARN] XAMPP Apache not found at %XAMPP% - start it from the XAMPP Control Panel
    )
)

rem ---------- 2. MySQL ----------
echo [2/5] MySQL...
powershell -NoProfile -Command "(Test-NetConnection -ComputerName 127.0.0.1 -Port 3306 -WarningAction SilentlyContinue).TcpTestSucceeded" | findstr /i "True" >nul
if !errorlevel! == 0 (
    echo [OK] MySQL already listening on port 3306
) else (
    if exist "%XAMPP%\mysql\bin\mysqld.exe" (
        start "FindTrack MySQL" /min "%XAMPP%\mysql\bin\mysqld.exe" --defaults-file="%XAMPP%\mysql\bin\my.ini" --standalone
        timeout /t 3 /nobreak >nul
        echo Started MySQL from %XAMPP% > "%PIDS%\mysql.started"
        echo [OK] MySQL starting (standalone, minimized window)
    ) else (
        echo [WARN] XAMPP MySQL not found - start it from the XAMPP Control Panel
    )
)

rem ---------- 3. FastAPI AI service ----------
echo [3/5] FastAPI AI service (127.0.0.1:8001)...
if exist "%PIDS%\ai.pid" (
    echo [INFO] AI service already has a PID file - run stop.bat first if it is stale
)
powershell -NoProfile -Command ^
 "$p = Start-Process -FilePath '%VPY%' -ArgumentList '-m','uvicorn','--app-dir','%ROOT%\python-ai','main:app','--host','127.0.0.1','--port','8001' -WorkingDirectory '%ROOT%\python-ai' -WindowStyle Hidden -RedirectStandardOutput '%ROOT%\storage\logs\uvicorn.out.log' -RedirectStandardError '%ROOT%\storage\logs\uvicorn.err.log' -PassThru; Write-Output $p.Id" > "%PIDS%\ai.pid" 2>nul
if !errorlevel! neq 0 (
    echo [FAIL] Could not start the AI service.
    goto :fail
)
set /p AIPID=<"%PIDS%\ai.pid"
echo [OK] AI service started (PID !AIPID!)

rem ---------- 4. Telegram bot ----------
echo [4/5] Telegram bot (long polling)...
powershell -NoProfile -Command ^
 "$p = Start-Process -FilePath '%VPY%' -ArgumentList '%ROOT%\telegram-bot\bot.py' -WorkingDirectory '%ROOT%\telegram-bot' -WindowStyle Hidden -RedirectStandardOutput '%ROOT%\storage\logs\telegram.out.log' -RedirectStandardError '%ROOT%\storage\logs\telegram.err.log' -PassThru; Write-Output $p.Id" > "%PIDS%\bot.pid" 2>nul
if !errorlevel! neq 0 (
    echo [WARN] Telegram bot failed to start - check TELEGRAM_BOT_TOKEN in config\.env
) else (
    set /p BOTPID=<"%PIDS%\bot.pid"
    echo [OK] Telegram bot started (PID !BOTPID!)
)

rem ---------- 5. health check + URLs ----------
echo [5/5] Health check...
timeout /t 4 /nobreak >nul
"%VPY%" "%ROOT%\scripts\health_check.py" --warn-only

echo.
echo ============================================================
echo  FindTrack AI services are starting.
echo    Website  : http://localhost            (login admin / Admin@12345)
echo    AI API   : http://localhost/ai/health  (same-origin route)
echo    Telegram : the bot polls; nothing to open here
echo  Phone access: run scripts\cloudflare_quick_tunnel.bat
echo  Stop everything: scripts\stop.bat
echo ============================================================
popd >nul
endlocal
exit /b 0

:fail
popd >nul
endlocal
exit /b 1
