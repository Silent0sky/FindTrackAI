# FindTrack AI - Local Windows Installation Guide (step by step)

Time needed: ~45-60 minutes (most of it pip downloads). Do the phases in order
and test each one before moving on.

## Phase 0 - Install the base software (one time)

1. **XAMPP (PHP 8.2+, Apache, MariaDB)** - https://www.apachefriends.org
   Install to `C:\xampp` (default). Do NOT start services yet.
2. **Python 3.11** (3.10-3.12 also fine) - https://www.python.org/downloads/
   Tick **"Add python.exe to PATH"**.
3. **Cloudflared** (optional, for phone access) - the quick-tunnel script can
   install it via `winget` for you.

Copy the FindTrack AI folder to `C:\FindTrackAI\` (avoid spaces in the path).

## Phase 1 - Hardware detection FIRST

```bat
cd C:\FindTrackAI
python scripts\detect_system.py
```

- Confirms: Windows version, laptop model, CPU, RAM, free disk, NVIDIA GPU
  name, VRAM, driver version, CUDA runtime, Python version, PyTorch status.
- Saved to `scripts\hardware_report.txt`.
- The GPU decision matrix that the installer follows is documented in
  `documentation\HARDWARE_COMPATIBILITY.md`. **No GPU packages are installed
  before this report is produced.**

## Phase 2 - Automated installation

```bat
scripts\install.bat
```

What it does (and what a failure looks like):

1. Finds Python (`py -3.11` -> `py -3.12` -> `python`). Missing -> clear error.
2. Re-runs hardware detection (writes `hardware_report.json`).
3. Checks XAMPP at `C:\xampp` (override: `install.bat D:\xampp`).
4. Creates `python-ai\venv`.
5. Picks the PyTorch index from the GPU report:
   - driver >= 531.14 -> cu121 wheels
   - driver >= 511.23 -> cu118 wheels
   - no GPU / old driver -> CPU wheels
6. Installs `python-ai\requirements.txt` + `telegram-bot\requirements.txt`.
7. **Verifies `torch.cuda.is_available()`** - prints GPU mode or an explicit
   CPU-fallback warning (this is the honest check; nothing is assumed).
8. Creates all storage directories and `config\.env` from `.env.example`
   with a random 64-hex `AI_API_KEY` (never overwrites an existing .env).
9. Imports `database\findtrack.sql` (creates the `findtrack` database, 24
   tables, roles, admin user) and `seed_demo.sql` (fictional demo data:
   public directory cases, found/reunited wall, sample Telegram alerts).
   On an EXISTING (pre-V2) database it applies `database\migration_v2.sql`
   automatically instead - old statuses are mapped with no data loss.
10. Installs the Apache configuration (backs up `httpd.conf`, adds the
    `Include` + proxy modules, runs `httpd -t` syntax validation).
11. Runs the full health check.

If any step fails the installer stops with an explanation - fix and re-run;
it is safe to re-run (it skips completed steps where possible).

## Phase 3 - Configure secrets

Edit `C:\FindTrackAI\config\.env`:

```ini
TELEGRAM_BOT_TOKEN=1234567890:AA...   (from @BotFather, only if you want Telegram)
APP_URL=http://localhost              (replace with your tunnel URL when remote)
DB_PASSWORD=                          (recommended: set a MySQL password, then put it here)
```

## Phase 4 - Start everything

```bat
scripts\start.bat
```

Starts Apache + MySQL (unless already running), then the AI service
(127.0.0.1:8001) and the Telegram bot **only if a token is configured**,
then prints the health check. URLs:

- Portal: `http://localhost`
- AI health: `http://localhost/ai/health`
- phpMyAdmin: `http://localhost/phpmyadmin`

Log in with `admin / Admin@12345` and **change the password immediately**
(Admin > Users).

## Phase 5 - Verify each service (test before you trust)

```bat
scripts\health_check.bat
```

Expected output: `[ OK ]` for Apache, MySQL, AI FastAPI, GPU/CUDA (or an
explicit CPU-mode WARN), Telegram, Storage. Then:

```bat
python scripts\generate_demo_media.py
```

Upload one placeholder image as a sighting (Investigation > Add sighting) to
watch the queue work honestly: the job completes with "0 persons detected"
because the placeholder contains no people.

## Phase 6 - Remote access from your Android phone (Cloudflare Tunnel)

Quick tunnel (random URL, for testing):

```bat
scripts\cloudflare_quick_tunnel.bat
```

Copy the `https://xxxx.trycloudflare.com` URL into the phone browser.
Update `APP_URL` in `config\.env` so Telegram messages carry a working link.

**Only port 80 is tunneled.** MySQL (3306) and the AI service (8001) stay on
loopback - never add ProxyPass or ingress rules for them. getUserMedia camera
access works on the HTTPS tunnel URL (it would be blocked on plain HTTP).

Permanent named tunnel with your own domain (optional, separate exercise):

```bat
cloudflared tunnel login
cloudflared tunnel create findtrack
cloudflared tunnel route dns findtrack demo.yourdomain.com
cloudflared tunnel run --config config.yml   (ingress: findtrack.yourdomain.com -> http://localhost:80)
```

## Phase 7 - Run the demo workflow

See `documentation\DEMO_WALKTHROUGH.md` - it now includes the public portal
(missing-persons directory, no-login sighting submission with CAPTCHA,
"Found & Reunited" wall) and the Telegram public-channel workflow
(MISSING_ALERT / FOUND_ALERT with duplicate prevention).

## Upgrading an existing installation (V1 -> V2)

If your database was created by the previous version:

```bat
scripts\db_setup.py          (auto-applies database\migration_v2.sql)
:: or manually:
C:\xampp\mysql\bin\mysql.exe -u root --password= findtrack < C:\FindTrackAI\database\migration_v2.sql
```

Status mapping: OPEN/INVESTIGATING -> ACTIVE_MISSING,
SIGHTING_PENDING_REVIEW -> SIGHTING_RECEIVED, MATCH_VERIFIED -> VERIFIED_FOUND,
CLOSED_FOUND/CLOSED_UNRESOLVED -> CLOSED. Then stop.bat / start.bat.

## Uninstall / reset

```bat
scripts\stop.bat
```
- Remove tunnel: close the cloudflared window.
- Drop the database: `C:\xampp\mysql\bin\mysql.exe -u root -e "DROP DATABASE findtrack;"`
- Remove Apache config: restore `C:\xampp\apache\conf\httpd.conf.findtrack-backup`
  and delete `conf\extra\httpd-findtrack.conf`.
- Delete the folder `C:\FindTrackAI\` (media and logs are all inside it).
