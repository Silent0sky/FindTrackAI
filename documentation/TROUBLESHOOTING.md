# FindTrack AI - Troubleshooting

Symptom-first format. Every item below corresponds to behaviour actually
implemented in the code (no silent failures).

## Installer

**`Python not found in PATH`** - Reinstall Python 3.11 with "Add python.exe to
PATH" ticked, or fix PATH manually. Verify with `py --version`.

**`PyTorch installation failed`** - usually a proxy/firewall blocking
`download.pytorch.org`. Try once more; on corporate networks run
`pip install torch torchvision --index-url https://download.pytorch.org/whl/cu121 -v`
manually to see the real error. Offline lab? Install the CPU wheel from a USB
stick (docs: PyTorch "get started locally" page lists the wheel files).

**`torch.cuda.is_available()` prints False although the GPU exists** - the
NVIDIA driver is older than the CUDA wheel requires (cu121 needs >= 531.14 on
Windows). Update the driver from https://www.nvidia.com/drivers, re-run
`install.bat`. Meanwhile the system runs correctly on CPU - this is the
designed fallback, not a defect.

**`Database setup failed`** - MySQL is not running. Start it from the XAMPP
Control Panel (MySQL row -> Start), then re-run `install.bat`. If MySQL itself
refuses to start: check port 3306 occupancy (`netstat -ano | findstr :3306`)
and look at `C:\xampp\mysql\data\mysql_error.log`.

**`APACHE_CONFIG_ERROR`** - `httpd -t` rejected something (often a custom port
or a missing module in a modified XAMPP). Restore the backup
`C:\xampp\apache\conf\httpd.conf.findtrack-backup`, fix, and re-run
`scripts\install_apache_config.py`. If `mod_proxy` cannot be enabled on your
XAMPP build, the portal still works fully: PHP talks to the AI service via
loopback cURL (`website\config\ai_client.php`), only the optional same-origin
`/ai/` route disappears.

## Services

**Port 80 busy (Apache fails to start)** - IIS/SSMS/"World Wide Web Publishing
Service" often holds it: `net stop was` / disable W3SVC, or change XAMPP to
port 8080 (then also change the tunnel URL to http://localhost:8080).

**MySQL shuts down immediately** - corrupt ibdata or another mysqld running.
Check `C:\xampp\mysql\data\mysql_error.log`.

**AI service fails / job stays QUEUED forever** - look at
`storage\logs\ai.log` and `storage\logs\uvicorn.err.log`:
- `YOLO load failed` + SSL error: first-run weight download blocked. Download
  `yolov8n.pt` manually from the official Ultralytics GitHub releases into
  `models\yolo\yolov8n.pt` and restart.
- `CUDA out of memory`: lower `MAX_FRAMES` / keep `MAX_WORKERS=1`; the system
  already calls `torch.cuda.empty_cache()` after each frame.
- Port 8001 already used by another app: change `AI_PORT` in `config\.env`
  and update Apache conf accordingly (or just keep loopback-only usage).

**Telegram bot exits immediately** - `TELEGRAM_BOT_TOKEN` missing/invalid in
`config\.env`, or the DB is down (bot reads the notifications queue).
Deliveries marked FAILED with "Forbidden: bot can't initiate conversation
with a user" mean the user never pressed **Start** on the bot once - that is a
Telegram rule, not a bug: open the bot, press Start, then /link again.

## Web portal

**Blank page / 503 "not configured"** - `config\.env` missing; run the
installer's step 8 (`python scripts\gen_env.py`).

**503 "Database connection failed"** - MySQL stopped, or credentials changed
without updating `config\.env`.

**Upload rejected (size)** - the PHP limits come from the Apache vhost
(`upload_max_filesize 210M`, `post_max_size 220M`). If you serve the site from
plain htdocs instead of the vhost, raise them in `C:\xampp\php\php.ini`.

**Video processing fails with "Cannot open video file"** - codec unsupported
by OpenCV (rare with MP4/WebM). Convert to H.264 MP4, or install standalone
ffmpeg (`winget install Gyan.FFmpeg`) for debugging - OpenCV wheels already
bundle FFmpeg decode libraries.

**"Video duration ... exceeds the configured maximum"** - by design. Trim the
clip or raise `MAX_VIDEO_SECONDS` in `config\.env`.

**Camera page says getUserMedia unavailable** - browser rule: camera access
requires **HTTPS or localhost**. Use `http://localhost` on the laptop or the
Cloudflare HTTPS URL on the phone; plain `http://192.168.x.x` will be blocked
by the browser.

**/ai/ returns 401** - the `X-API-Key` header is missing (browser calls need
the key; the portal sends it server-side). Health (`GET /ai/health`) is the
only keyless endpoint.

**Similarity results look low** - DINOv2 may have fallen back to HOG
(offline first run). Check `AI models features=method` on the health page:
`hog_fallback` means the torch-hub download failed - connect to the internet
once, restart, and the method becomes `dinov2_vits14`. HOG-DINO vectors are
never mixed; re-index case references after switching methods (re-upload
reference photos).

**DINOv2 fails with an "Authorization" or "rate limit" error in ai.log** -
torch.hub queries the GitHub API to resolve the repo, and corporate/shared
networks sometimes rate-limit api.github.com. Retry later, or set
`GITHUB_TOKEN=<a GitHub personal access token>` as a Windows environment
variable and restart the AI service (torch.hub uses it automatically).
The HOG/pixel fallback keeps everything working meanwhile.

**phpMyAdmin 403** - the FindTrack vhost aliases it; if you removed the alias
section, use the CLI instead:
`C:\xampp\mysql\bin\mysql.exe -u root findtrack`.

## Logs location map

| What | Where |
|------|-------|
| AI service | `storage\logs\ai.log`, `uvicorn.out/err.log` |
| Telegram bot | `storage\logs\telegram.log`, `telegram.out/err.log` |
| PHP errors | `storage\logs\php-error.log` |
| Apache | `C:\xampp\apache\logs\findtrack-error.log` |
| Audit trail | DB table `audit_logs` (Admin > Reports/DB) |
| Hardware | `scripts\hardware_report.txt` |
