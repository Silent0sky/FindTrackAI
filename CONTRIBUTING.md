# Contributing to FindTrack AI

Thank you for considering a contribution! This is an academic project with a
clear scope — please keep changes aligned with it.

## Ground rules

1. **Scope:** authorized missing-person *assistance* only. No paid APIs, no
   cloud inference, no surveillance/biometric identification features, no
   hidden recording.
2. **Honesty first:** never claim a feature works without verifying it. The
   test suite uses explicit `PASSED / FAILED / BLOCKED / NOT TESTED`
   statuses — keep that convention.
3. **Local-first:** the app must keep running on a plain Windows + XAMPP
   machine without internet.
4. **Privacy by approval:** public surfaces may only show officer-approved
   fields; AI candidates are always pending human verification.

## Getting started

```bash
# 1. clone
git clone https://github.com/YOUR-USERNAME/FindTrack-AI.git
cd FindTrack-AI

# 2. set up the environment (Windows)
scripts\install.bat --with-demo
scripts\start.bat

# 3. run the test suite
tests\run_all.bat          # or: php tests/run_all.php
```

## Making a change

1. Branch from `main`: `git checkout -b feature/short-name`.
2. Make the change; keep the style of the surrounding code
   (PSR-ish PHP, `declare(strict_types=1)`, typed Python).
3. Add or update tests in `tests/` for new behaviour:
   - PHP suites live in `tests/php/` and run against the SQLite mirror of the
     real schema — see `tests/README.md`.
   - Python suites live in `tests/python/`.
4. Run the whole suite: `php tests/run_all.php` — it must exit 0
   (BLOCKED items are fine with a documented reason).
5. Update documentation that describes the changed behaviour
   (`README.md`, `documentation/*.md`).
6. Commit with a clear message (`feat:`, `fix:`, `docs:`, `test:` prefix).

## Submitting

Open a pull request with:

- what changed and why,
- which test suites you ran and their summary line,
- screenshots only for UI changes (fictional demo data only!).

## Reporting security issues

See [SECURITY.md](SECURITY.md) — please do not open public issues for
exploitable problems.
