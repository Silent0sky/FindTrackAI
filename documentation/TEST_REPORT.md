# FindTrack AI — Test Report

**Suite:** `tests/` (master runner: `php tests/run_all.php`)
**Environment of this run:** Linux CI sandbox — PHP 8.3.14 CLI (pdo_sqlite,
sqlite3, curl, fileinfo, gd, mbstring), Python 3.12 with NumPy/OpenCV/FastAPI.
**Database under test:** SQLite mirror built from the shipped
`database/findtrack.sql` + `database/seed_demo.sql` (semantically equivalent
transpile; see `tests/README.md`). On the Windows deployment PC the same
suites can run against real MariaDB via `FT_TEST_DSN`.

**Honesty rule applied throughout:** a check is only `PASSED` when its code
path actually executed here. Anything this environment cannot verify is
reported `BLOCKED` or `NOT TESTED` with the exact missing prerequisite.

## Result summary (this run)

| Verdict | Checks |
|---------|--------|
| **PASSED** | **243** |
| **FAILED** | **0** |
| **BLOCKED** | **10** |
| **NOT TESTED** | **0** |

Full machine-readable output: `tests/results/last_run.json`, one JSON per
suite in `tests/results/`.

---

## 1. PHP suites

### 1.1 Syntax validation — `tests/php/syntax_test.php` — **PASSED (53/53)**

`php -l` on all 53 PHP files of the project — no syntax errors.

### 1.2 Authentication & RBAC — `tests/php/auth_test.php` — **PASSED (24/24)**

| Check | Status |
|-------|--------|
| admin / officer / family login with seeded demo credentials | PASSED |
| roles attached to each session (ADMIN / INVESTIGATION_OFFICER / FAMILY_MEMBER) | PASSED |
| wrong password, unknown user, empty credentials rejected | PASSED |
| failed + successful logins recorded in `audit_logs` | PASSED |
| 5 failures trip the 15-minute login throttle (6th attempt blocked even with the correct password) | PASSED |
| `LOGIN_BLOCKED` audit entry written | PASSED |
| `require_role` blocks anonymous users and wrong roles (family→ADMIN, officer→ADMIN) | PASSED |
| correct roles pass their guards | PASSED |
| case access matrix: admin sees all; officer sees assigned only; family sees linked only | PASSED |

### 1.3 Security controls — `tests/php/security_test.php` — **PASSED (14/14)**

| Check | Status |
|-------|--------|
| POST without CSRF token → rejected (403) | PASSED |
| POST with wrong CSRF token → rejected | PASSED |
| POST with valid session token → accepted | PASSED |
| genuine PNG upload accepted | PASSED |
| text file renamed `.jpg` rejected by MIME sniffing | PASSED |
| PHP webshell upload rejected | PASSED |
| 16 MB file rejected (15 MB image limit) | PASSED |
| fake video content rejected | PASSED |
| hostile case name (`<script>`, `"><img onerror>`) rendered escaped on the public directory (no raw markup) | PASSED |
| anonymous request for a private sighting photo returns no bytes | PASSED |
| unlinked family member gets 403 on another case's photo | PASSED |
| approved public reference photo served anonymously | PASSED |
| rate-limit counter counts 5 submissions/IP/hour | PASSED |
| submissions older than 1 hour do not count (window check) | PASSED |

### 1.4 Database integration — `tests/php/database_test.php` — **PASSED (53/53)**

All 19 core tables exist; V2 public columns present (`is_public`,
`public_fields`, `public_description`, `is_public_success`, `resolved_at`,
`reference_code`, `reporter_ip`, `media_files.is_public`); no orphaned
foreign keys in seeded data; 5 demo cases; unique sighting reference codes;
full `change_case_status` lifecycle (SIGHTING_RECEIVED → … → VERIFIED_FOUND
with `resolved_at` stamp, wall publication, revert unpublishes, no duplicate
history rows); family notifications queued (`VERIFIED_FOUND` present);
transitions audited; duplicate `MISSING_ALERT` collapses to one row;
second alert type allowed; channel test messages not deduped; telegram
settings upsert; `migration_v2.sql` contains no DROP/DELETE/TRUNCATE.

### 1.5 End-to-end workflow — `tests/php/workflow_test.php` — **PASSED (34/34)**

| Journey | Verified steps | Status |
|---------|----------------|--------|
| Login | all three roles authenticate; wrong password rejected | PASSED |
| Family submits case | DRAFT created, family auto-linked, reference photo stored privately | PASSED |
| Admin approves + publishes | case → ACTIVE_MISSING, `is_public=1`, approved fields set | PASSED |
| Directory search | finds case by name / city / case-id; friendly empty state | PASSED |
| Public case detail | approved name shown, sighting CTA present; **private case not reachable** | PASSED |
| Public sighting | CAPTCHA OK → stored `PENDING_REVIEW` with `SIGHT-` reference, case → SIGHTING_RECEIVED, receipt shows reference code | PASSED |
| Public sighting (bad CAPTCHA) | rejected, nothing stored | PASSED |
| AI offline path | submission fails **honestly** ("AI service unreachable"), no fabricated score | PASSED |
| Officer verification | → `VERIFIED_FOUND`, `resolved_at` stamped, wall entry published, family notification queued | PASSED |
| Found wall | published name appears, counter renders | PASSED |
| CSV export | report header + similarity disclaimer | PASSED |
| Dashboards | admin / officer / family all render | PASSED |

---

## 2. Python suites

### 2.1 Syntax validation — `tests/python/syntax_test.py` — **PASSED (18/18)**

`py_compile` on all python-ai, telegram-bot and scripts modules.

### 2.2 Module imports — `tests/python/import_test.py` — **5 PASSED, 2 BLOCKED**

| Check | Status |
|-------|--------|
| import settings / feature_extraction / matching / camera_manager / video_processor | PASSED |
| import detection / job_manager / main (torch-dependent) | **BLOCKED** — torch+ultralytics not installed in this sandbox (they are installed by `scripts\install.bat` on the deployment PC) |
| import telegram-bot db/notifications | **BLOCKED** — python-telegram-bot not installed in this sandbox |
| package availability report (numpy, cv2, fastapi, uvicorn, requests, PIL present; torch, ultralytics, faiss, telegram, dotenv absent) | INFO |

### 2.3 Device detection — `tests/python/device_test.py` — **1 BLOCKED**

| Check | Status |
|-------|--------|
| PyTorch device detection (CUDA/CPU) | **BLOCKED** — torch not installed here. On the deployment PC this prints GPU name/VRAM or validates the CPU fallback. |

### 2.4 Image processing — `tests/python/image_processing_test.py` — **PASSED (10/10)**

Synthetic JPEG encode/decode round-trip; sharpness metric > 50 on detailed
synthetic frames; blank frame near-zero sharpness (quality gate); mean
brightness sane; shipped feature extractor loads in fallback mode
(`hog_fallback`, 4356-dim) without torch; feature vector L2-normalised
(norm 1.000); two different synthetic images → different vectors
(cos 0.952); `video_processor` imports.

### 2.5 Similarity matching — `tests/python/similarity_test.py` — **PASSED (17/17)**

Cosine math (identical → 1.0, orthogonal → 0.0, opposite clamps to 0.0,
zero-vector → 0.0, no NaN); per-case JSON index round-trip (2 refs stored,
method reported, stored-vector query returns that ref first at >0.999,
best-first ordering); method-mismatch guard refuses cross-method scores;
dimension-mismatch returns empty; unknown case returns empty; index removal;
PHP `job_poll.php` ingestion stores candidates `PENDING_REVIEW` and never
writes `VERIFIED`; API responses carry the "not an identity probability"
disclaimer.

### 2.6 Model loading — `tests/python/model_loading_test.py` — **2 BLOCKED**

| Check | Status |
|-------|--------|
| YOLO load + inference on a real frame | **BLOCKED** — weights (`models/yolo/yolov8n.pt`) and torch live on the deployment PC; `scripts\install.bat` downloads the weights |
| DINOv2 load via torch.hub | **BLOCKED** — same prerequisite (HOG fallback verified instead) |

---

## 3. Integration suites

### 3.1 AI API — `tests/integration/ai_api_test.py` — **4 BLOCKED**

`GET /health`, API-key enforcement, `POST /process-image` job creation,
`GET /job-status` — all **BLOCKED** because the FastAPI service is not
running in this sandbox (no torch venv). Start it with
`scripts\start.bat` and re-run on the deployment PC. The PHP→AI client path
itself is covered by the honest-fail probe in the E2E suite.

### 3.2 Telegram workflow — `tests/integration/telegram_test.py` — **15 PASSED, 1 BLOCKED**

Bot command surface (`start/help/link/status/unlink`, `/start CODE` →
verified linking flow, refuses to run without a token); candidate
notification carries "not confirmation of identity"; `VERIFIED_FOUND`
notification exists; `publish_channel` is a separate function from private
`deliver`; linking codes are one-time (`used_at`) + expiring (`expires_at`);
**no BotFather-shaped token in any shipped file** (scanned website,
python-ai, telegram-bot, database, scripts, config, tests). Real delivery —
**BLOCKED**: needs a bot token + internet (verify with the Admin → Telegram
"Send test message" button).

---

## 4. Explicitly NOT TESTED in this environment (with reasons)

| Item | Reason | How to verify on the deployment PC |
|------|--------|-------------------------------------|
| Real AI matching scores from YOLO + DINOv2 | Requires model weights + GPU/CPU PyTorch venv | `tests\python\model_loading_test.py` + submit a real sighting from the portal |
| Real Telegram delivery (channel + family) | Requires a real bot token and internet | Admin → Telegram → *Send test message*; link a family account with `/link CODE` |
| XAMPP Apache + MySQL (MariaDB) full-stack run | No Windows/XAMPP in this environment | `scripts\start.bat` then `scripts\health_check.bat` (all-green) |
| Browser camera capture (webcam permission, Android HTTPS) | Requires a real browser + device | Camera page over HTTPS/tunnel on a phone |
| NVIDIA CUDA inference | No GPU in this environment | `tests\python\device_test.py` on the GPU machine |
| Mobile-browser layout of the public directory | Requires a physical Android device | open `http://<LAN-IP>/public/missing-persons.php` on the phone |

These items are **not** claimed as working beyond what the code review and
contract tests above could verify.

## 5. Known limitations (documented, by design)

- Similarity scores are **visual similarity measures, not identity
  probabilities**; every identification is a human decision.
- One `MISSING_ALERT` + one `FOUND_ALERT` per case (duplicate prevention by
  unique key); re-publishing resets the row and re-sends once.
- Telegram photo messages need an approved public photo; otherwise a
  text-only alert is sent.
- Public pages expose only officer-approved fields; family contacts,
  private addresses, investigation notes and AI crops are never published.
