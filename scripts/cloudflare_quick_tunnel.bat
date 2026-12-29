@echo off
setlocal
title FindTrack AI - Cloudflare quick tunnel
rem =====================================================================
rem Creates a temporary HTTPS URL (https://xxxx.trycloudflare.com) that
rem exposes ONLY http://localhost:80 (the website + /ai/ proxy).
rem
rem NEVER expose extra ports: MySQL 3306 and the AI port 8001 must stay
rem internal. This script tunnels the web port only.
rem
rem The random URL changes every run - update APP_URL in config\.env for
rem correct Telegram portal links, or configure a permanent named tunnel
rem (see documentation\INSTALLATION.md, section 9).
rem =====================================================================

where cloudflared >nul 2>&1
if errorlevel 1 (
    echo cloudflared not found. Installing via winget ^(official Cloudflare package^)...
    winget install --id Cloudflare.cloudflared -e --accept-source-agreements --accept-package-agreements
    if errorlevel 1 (
        echo [FAIL] winget install failed. Download cloudflared manually from:
        echo        https://developers.cloudflare.com/cloudflare-one/connections/connect-networks/downloads/
        echo        and place cloudflared.exe on PATH.
        exit /b 1
    )
)

echo.
echo Starting Quick Tunnel for http://localhost:80 ...
echo Copy the https://...trycloudflare.com URL shown below into your Android
echo phone browser. Keep this window open while you use the tunnel.
echo.
echo NOTE: browser camera access (getUserMedia) works on the tunnel because
echo it is HTTPS. It does NOT work on plain http://LAN-IP - that is a browser
echo security rule, not a FindTrack AI limitation.
echo.

cloudflared tunnel --url http://localhost:80
