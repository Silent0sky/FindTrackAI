# FindTrack AI — Project Audit

**Scope:** every module of the application (PHP portal, Python AI engine,
Telegram bot, database, install scripts, documentation).
**Method:** static review of the source + execution of the automated test
suite in `tests/` (see `documentation/TEST_REPORT.md` for the raw results).
**Corrections were applied directly to the source in this round; the table
below records what was found and what was done.**

---

## 1. Summary

| Area | Files | Verdict before this round | Verdict after |
|------|-------|---------------------------|---------------|
| PHP portal (auth, RBAC, cases, sightings, public portal) | 30 pages + 7 config modules | Working; 1 critical upload bug | **Fixed and verified** |
| Python AI engine (FastAPI, YOLO, DINOv2, matching) | 9 modules | Working; 1 health-endpoint crash path | **Fixed and verified** |
| Telegram bot + notifications | 3 modules | Working | **Verified (code level)** |
| Database schema + migration | 3 SQL files | Working | **Verified (additive migration)** |
| Install/start scripts (Windows) | 8 scripts | Working | **Reviewed, no defects found** |
| Documentation | 6 documents | Mostly accurate | **Rebuilt/expanded** |
| Tests | *none as a formal suite* | ad-hoc scripts outside the repo | **New `tests/` suite (243 checks)** |

---

## 2. Defects found and correction status

### Critical (fixed)

| # | Location | Finding | Correction | Status |
|---|----------|---------|------------|--------|
| C-1 | `website/public/report-sighting.php` → `store_private_upload()` | Anonymous public submissions passed `uploaded_by = 0`, but `media_files.uploaded_by` carries `FOREIGN KEY ... REFERENCES users(id)`. On MySQL every anonymous public sighting upload would abort with an integrity error → 500 for visitors. | Parameter is now `?int $userId` and the public path passes `NULL` (schema allows `ON DELETE SET NULL`). Verified by the E2E suite (submission with photo now stored). | **FIXED** |
| C-2 | `website/media.php` | Files were resolved as `BASE_PATH + storage_path`, but uploads store paths like `private/cases/1/x.jpg` while files physically live under `storage/private/...`. **No media file could ever be served** (public directory photos, case photos, candidate crops → all 404 "File missing from private storage"). | Multi-root resolution (STORAGE_PATH / PRIVATE_PATH / BASE_PATH) + `..`-traversal guard + realpath containment check inside `storage/private`. Verified by the security suite (public photo served anonymously, private photo protected). | **FIXED** |
| C-3 | `website/api/job_poll.php` | AI crop results were resolved as `storage/ + ai_crops/...` while Python saves them under `storage/private/ai_crops/...` → `is_file()` failed → **candidate crops were never registered into `media_files`**, so AI review pages showed candidates without crop images. | Resolved against `PRIVATE_PATH` and registered with the `private/`-prefixed storage path (matches the media.php convention). | **FIXED** |
| C-4 | `python-ai/main.py` `GET /health` | `import torch` inside the handler — on a partial install (torch missing) the health endpoint itself crashed with 500. `start.bat`, the PHP health page and install checks depend on `/health`, so a partial install broke the whole self-check loop. | Torch import wrapped; `/health` now reports `device.torch_installed: false` and stays `ok: true`. | **FIXED** |

### Minor (fixed)

| # | Location | Finding | Correction | Status |
|---|----------|---------|------------|--------|
| M-1 | `python-ai/main.py` `job_status()` | Dead code block (empty `try/except/pass` that referenced unused constants). | Removed; unused `STATUS_*` imports cleaned up. | **FIXED** |
| M-2 | `tests/` (new) | XSS probe initially asserted on the escaped entity text (`onerror=` present = leak) which produces a false alarm because escaping renders the payload inert. | Probe now asserts on **raw** markup only (`<script>alert(…`, `"><img`, `<img … onerror=`). | **FIXED (test)** |

### Verified as already correct (no change needed)

- **SQL injection:** all queries use PDO prepared statements; `PDO::ATTR_EMULATE_PREPARES = false`; zero string-concatenated SQL in request paths (checked by scripted scan).
- **XSS:** all dynamic output goes through `e()` (htmlspecialchars, ENT_QUOTES). Verified with a hostile `<script>…"><img onerror>` case name rendered through the real directory page.
- **CSRF:** per-session token, `hash_equals` comparison, enforced in the bootstrap for every POST (JSON endpoints validate their own header/body contract); session ID rotated on login.
- **Passwords:** `password_hash`/`password_verify` (bcrypt); login throttling (5 fails / 15 min per username-or-IP) writes `LOGIN_FAIL`/`LOGIN_BLOCKED` audit rows.
- **RBAC:** `require_role` guards on every internal page; case-level authorization (`admin = all`, `officer = assigned`, `family = linked`) enforced in `can_access_case` and in `media.php`; candidate crops restricted to admin/officer.
- **Uploads:** finfo MIME sniffing (not extension), extension whitelist, size caps (images 15 MB, videos 200 MB), random UUID filenames, files stored **outside** the web root in `storage/private/` and reachable only through `media.php`.
- **Telegram:** token only in `config/.env` (admin UI saves it write-only, never renders it back); one `MISSING_ALERT` + one `FOUND_ALERT` per case enforced by a UNIQUE key; deliveries logged with Telegram message IDs; 5-attempt retry; family notifications are a separate code path from the public channel.
- **AI ethics contract:** similarity stored and displayed as *visual similarity*; every candidate row created `PENDING_REVIEW`; VERIFIED status only reachable through an explicit human `review_decisions` action; CSV exports and public pages carry the "not an identity probability" disclaimer; the found-wall only counts human-verified cases published by an officer.
- **Migration safety:** `database/migration_v2.sql` contains no DROP/DELETE/TRUNCATE (verified by the database suite); `db_setup.py` applies it idempotently.

---

## 3. Feature inventory with implementation status

| Feature | Status | Notes |
|---------|--------|-------|
| Login/logout, 3 roles (Admin / Investigation Officer / Family) | Implemented + tested | `auth.php`, throttled, audited |
| Admin dashboard (users, cases, cameras, Telegram, health, AI review, reports) | Implemented + tested | counters verified in E2E |
| Officer dashboard + sighting review + verification with recovery details | Implemented + tested | `investigation/`, `sightings/` |
| Family portal (submit case, my cases, sightings feed, Telegram link) | Implemented + tested | `family/` |
| Case lifecycle (8 statuses) + history + audit | Implemented + tested | `helpers.php::change_case_status` |
| Public directory (`public/missing-persons.php`) | Implemented + tested | search by name/city/case-id, status filter |
| Public case detail + verified-only timeline + map | Implemented + tested | private cases 404 |
| Public sighting submission (no login) | Implemented + tested | CAPTCHA, rate limit, consent, reference code |
| Public "Found & Reunited" wall with names | Implemented + tested | only human-verified + published |
| Media pipeline (upload → private storage → media.php) | **Fixed** (C-2) + tested | |
| AI service (FastAPI :8001, YOLO person detection, DINOv2/HOG features, cosine matching, job queue) | Implemented + code-level verified | real-model run needs weights on the deployment PC (BLOCKED in CI) |
| AI candidate review workflow | Implemented + contract-tested | PENDING_REVIEW enforced at ingestion |
| Telegram public channel alerts | Implemented + code-level verified | real delivery needs a token (BLOCKED in CI) |
| Telegram family private notifications | Implemented + code-level verified | linking codes one-time + expiring |
| Camera capture (browser webcam, sessions, heartbeats) | Implemented | browser-camera flows require a real browser (NOT TESTED in CI) |
| Reports + CSV export | Implemented + tested | similarity disclaimer embedded |
| Windows install scripts (`install.bat`, `start.bat`, `stop.bat`, `health_check.*`) | Present, syntax-verified | full GUI install run requires Windows (NOT TESTED in CI) |
| Documentation (README, SECURITY, API reference, installation, troubleshooting, hardware) | **Rebuilt this round** | see `documentation/` |

---

## 4. Unused / duplicate code removed

- `python-ai/main.py`: dead `try/except/pass` block in `job_status()` and unused `STATUS_*` imports — removed.
- No duplicate page logic found: shared layout, badges, uploads, notifications and status logic all live in `website/config/helpers.php` and are reused by every page.
- Legacy `scripts/*` ad-hoc test scripts from the development sandbox were **not** shipped; the formal `tests/` suite replaces them.

## 5. Dependencies

- `python-ai/requirements.txt` pins torch, ultralytics, OpenCV, FastAPI, uvicorn, NumPy (+ optional faiss-cpu) — all free/open-source.
- `telegram-bot/requirements.txt` pins python-telegram-bot + python-dotenv.
- No paid APIs, no cloud inference, no telemetry anywhere in the code (verified by grep for external endpoints: only `api.telegram.org` and loopback).

## 6. Open items (explicitly NOT fixed, with reason)

| Item | Reason |
|------|--------|
| Real Telegram delivery, real YOLO/DINOv2 inference, XAMPP/Apache stack run, Android-browser camera check | Require credentials / model weights / Windows GUI / physical devices — all reported BLOCKED / NOT TESTED in `documentation/TEST_REPORT.md` instead of being claimed. |
| Demo credentials `admin / Admin@12345` ship in the seed | Documented with a change-it warning in README + SECURITY (they are fictional demo rows, flagged `is_active`, and the README instructs to rotate them before any real use). |
