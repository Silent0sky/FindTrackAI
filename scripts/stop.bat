@echo off
setlocal EnableDelayedExpansion
title FindTrack AI - Stop services

rem =====================================================================
rem Stops ONLY the processes started by start.bat:
rem   - the PID file entries (venv python for AI service + Telegram bot)
rem   - Apache / MySQL ONLY when start.bat launched them (flag files)
rem Unrelated Python processes and Windows services are never touched.
rem =====================================================================

set "ROOT=%~dp0.."
pushd "%ROOT%" >nul
for %%I in ("%ROOT%") do set "ROOT=%%~fI"
set "XAMPP=%~1"
if "%XAMPP%"=="" set "XAMPP=C:\xampp"
set "PIDS=%ROOT%\storage\logs\pids"

rem ---------- 1. AI service ----------
if exist "%PIDS%\ai.pid" (
    set /p AIPID=<"%PIDS%\ai.pid"
    echo Stopping AI service (PID !AIPID!)...
    taskkill /PID !AIPID! /T /F >nul 2>&1
    del "%PIDS%\ai.pid" >nul 2>&1
) else (
    echo AI service: no PID file
)

rem ---------- 2. Telegram bot ----------
if exist "%PIDS%\bot.pid" (
    set /p BOTPID=<"%PIDS%\bot.pid"
    echo Stopping Telegram bot (PID !BOTPID!)...
    taskkill /PID !BOTPID! /T /F >nul 2>&1
    del "%PIDS%\bot.pid" >nul 2>&1
) else (
    echo Telegram bot: no PID file
)

rem ---------- 3. safety net: kill only OUR python processes ----------
rem Matches command lines that contain BOTH the project path AND our scripts,
rem so other Python programs on the machine are never affected.
powershell -NoProfile -Command ^
 "Get-CimInstance Win32_Process | Where-Object { $_.CommandLine -and $_.CommandLine -like '*FindTrackAI*' -and ($_.CommandLine -like '*uvicorn*' -or $_.CommandLine -like '*telegram-bot*bot.py*') -and $_.ExecutablePath -like '*python*' } | ForEach-Object { Write-Output ('Stopping leftover: ' + $_.ProcessId + ' ' + $_.CommandLine.Substring(0,[Math]::Min(80,$_.CommandLine.Length))); Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }"

rem ---------- 4. Apache / MySQL only if we started them ----------
if exist "%PIDS%\apache.started" (
    echo Stopping Apache (started by start.bat)...
    if exist "%XAMPP%\apache\bin\httpd.exe" "%XAMPP%\apache\bin\httpd.exe" -k stop >nul 2>&1
    del "%PIDS%\apache.started" >nul 2>&1
) else (
    echo Apache: not started by this project - leaving it running
)

if exist "%PIDS%\mysql.started" (
    echo Stopping MySQL (started by start.bat)...
    if exist "%XAMPP%\mysql\bin\mysqladmin.exe" "%XAMPP%\mysql\bin\mysqladmin.exe" -u root shutdown >nul 2>&1
    timeout /t 2 /nobreak >nul
    del "%PIDS%\mysql.started" >nul 2>&1
) else (
    echo MySQL: not started by this project - leaving it running
)

echo.
echo FindTrack AI services stopped.
popd >nul
endlocal
exit /b 0
