# Contributing to FindTrack AI

Thank you for considering a contribution! This is an academic project with a
clear scope — please keep changes aligned with it.

## Ground rules

1. **Scope:** authorized missing-person *assistance* only. No paid APIs, no
   cloud inference, no surveillance/biometric identification features, no
   hidden recording.
2. **Honesty first:** never claim a feature works without verifying it.
   Record hardware-dependent checks as untested when they cannot be run.
3. **Local-first:** the Flask app runs locally and can be used without
   internet after dependencies and model weights are installed.
4. **Privacy by approval:** public surfaces may only show officer-approved
   fields; AI candidates are always pending human verification.

## Getting started

```bash
# 1. clone
git clone https://github.com/YOUR-USERNAME/FindTrack-AI.git
cd FindTrack-AI

# 2. set up the environment (Windows)
python -m venv venv
venv\Scripts\activate
pip install -r requirements.txt
python app.py

# 3. run the test suite
python -m pytest tests -q
```

## Making a change

1. Branch from `main`: `git checkout -b feature/short-name`.
2. Make the change; follow the existing Python and template conventions.
3. Add or update focused pytest coverage in `tests/` for new behaviour.
4. Run the whole suite: `python -m pytest tests -q`.
5. Update documentation that describes the changed behaviour
   (`README.md`, `docs/*.md`, and `SECURITY.md` where relevant).
6. Commit with a clear message (`feat:`, `fix:`, `docs:`, `test:` prefix).

## Submitting

Open a pull request with:

- what changed and why,
- which test suites you ran and their summary line,
- screenshots only for UI changes (fictional demo data only!).

## Reporting security issues

See [SECURITY.md](SECURITY.md) — please do not open public issues for
exploitable problems.
