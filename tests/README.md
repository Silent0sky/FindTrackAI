# FindTrack AI — Test Suite

Practical test suite for the FindTrack AI application. Every suite prints
one of four honest statuses per check:

| Status       | Meaning |
|--------------|---------|
| `PASSED`     | The check ran and succeeded. |
| `FAILED`     | The check ran and failed (breaks the run). |
| `BLOCKED`    | This environment cannot run the check (missing PyTorch, no AI service, no Telegram token). **Not** a failure — but never silently upgraded to "passed". |
| `NOT TESTED` | Deliberately not verifiable here (e.g. real hardware, real phone). |

The results of the last run in this repository are documented in
[`documentation/TEST_REPORT.md`](../documentation/TEST_REPORT.md).

---

## Run everything

```bat
:: on Windows (XAMPP machine)
cd C:\FindTrackAI
tests\run_all.bat

:: or with an explicit PHP binary
set FT_PHP=C:\xampp\php\php.exe
C:\xampp\php\php.exe tests\run_all.php
```

```bash
# on Linux / CI (PHP CLI + python3 required)
php tests/run_all.php
```

Results are written to `tests/results/last_run.json` and `last_run.txt`,
plus one JSON file per suite.

Exit code is `0` when nothing FAILED; `BLOCKED`/`NOT TESTED` do not fail the
run (they are preserved in the report instead).

---

## What each suite covers

### PHP (`tests/php/`, needs PHP 8.1+ CLI, runs anywhere)

| Suite | File | What it verifies |
|-------|------|------------------|
| Syntax validation | `syntax_test.php` | `php -l` on every PHP file of the project. |
| Authentication & RBAC | `auth_test.php` | Login for all three seeded roles, wrong-password rejection, 5-tries login throttle, `require_role` guards, case-level access matrix (admin/officer/family), audit logging. |
| Security controls | `security_test.php` | CSRF token enforcement, XSS escaping of hostile case names, upload MIME sniffing (PNG accepted, text-as-.jpg / PHP-webshell / oversized rejected), private media access control, public-sighting rate limit. |
| Database integration | `database_test.php` | All 19 core tables exist, foreign-key integrity on seeded data, unique constraints (reference codes, publication dedup), the full `change_case_status` lifecycle incl. wall sync + family notifications, telegram settings upsert, additive-only migration file. |
| End-to-end workflow | `workflow_test.php` | The eight demo journeys: login, family case submission (DRAFT + auto link + photo), admin approval + publication, directory search by name/city/case-id, public case detail (+ private case blocked), public sighting submission with CAPTCHA (PENDING_REVIEW + reference code + SIGHTING_RECEIVED), honest AI-fail path, officer verification → VERIFIED_FOUND → found wall + notification, CSV export, all three dashboards. |

### Python (`tests/python/`, needs Python 3.10+ with NumPy/OpenCV)

| Suite | File | What it verifies |
|-------|------|------------------|
| Syntax validation | `syntax_test.py` | `py_compile` on all project Python files. |
| Module imports | `import_test.py` | Third-party package availability report + imports of the torch-free modules. Torch-dependent modules are BLOCKED when torch is absent. |
| Device detection | `device_test.py` | PyTorch import, CUDA availability, GPU name/VRAM, CPU fallback. BLOCKED without torch. |
| Image processing | `image_processing_test.py` | Synthetic-image encode/decode, sharpness/brightness quality gates, feature-extractor preprocessing, L2-normalised vectors. |
| Similarity matching | `similarity_test.py` | Cosine-similarity math (bounds, orthogonal, zero-vector), per-case JSON index round-trip, method-mismatch and dimension-mismatch guards, ordering, and the "candidates stay PENDING_REVIEW in PHP" contract. |
| Model loading | `model_loading_test.py` | Real YOLO + DINOv2 load exactly like `detection.py`/`feature_extraction.py` do. BLOCKED unless weights + torch exist on the machine. |

### Integration (`tests/integration/`)

| Suite | File | What it verifies |
|-------|------|------------------|
| AI API | `ai_api_test.py` | `/health` contract, API-key enforcement, job submission + status — while the service is RUNNING. BLOCKED when it is off. |
| Telegram | `telegram_test.py` | Bot command surface, separate public/private workflows, one-time expiring linking codes, no hardcoded BotFather-shaped token anywhere in the repo. Real delivery is BLOCKED without a token. |

---

## Database note

The runtime suites execute the **real** `database/findtrack.sql` +
`database/seed_demo.sql` (the shipped files, copied at test time). Where
MySQL is not available they run on a semantically equivalent SQLite mirror
(ENUM→TEXT, `NOW()`→datetime, MySQL upserts rewritten). To run the same
suites against a real MySQL instance instead:

```bash
set FT_TEST_DSN=mysql:host=127.0.0.1;dbname=findtrack_test
set FT_TEST_USER=root
set FT_TEST_PASS=
php tests/run_all.php
```

The mirror is for test verification only; production still uses MySQL via
XAMPP.

## Test data

All data used by the suites is **fictional demo data** (the `FT-DEMO-*`
seed + in-probe synthetic entries such as `WF Probe Person`) and synthetic
in-memory images. No real photographs or personal data are involved.

## Adding a test

1. Create `tests/php/<area>_test.php` (require `../lib/result.php` +
   `../lib/app_harness.php`) or `tests/python/<area>_test.py`
   (import `result.TestRecorder`).
2. Use `$t->passed/failed/blocked/notTested/check()` — pick BLOCKED when the
   environment is the limiting factor, never a fake pass.
3. Register the suite in `tests/run_all.php` (`$phpSuites` / `$pythonSuites`).
4. Update `documentation/TEST_REPORT.md` with the new honest results.
