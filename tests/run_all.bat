@echo off
REM ============================================================
REM FindTrack AI - run the complete test suite on Windows
REM Usage:  tests\run_all.bat
REM ============================================================
setlocal
cd /d "%~dp0.."

set PHP_BIN=php
if exist "C:\xampp\php\php.exe" set PHP_BIN=C:\xampp\php\php.exe
if defined FT_PHP set PHP_BIN=%FT_PHP%

echo Running FindTrack AI test suite with %PHP_BIN% ...
%PHP_BIN% tests\run_all.php
endlocal & exit /b %ERRORLEVEL%
