# Changelog

All notable changes to FindTrack AI are documented here.
Format based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/);
versioning is simple date-based for an academic project.

## [2.1.0] — 2026-12-24 — quality, tests & GitHub release

### Fixed
- **Public sighting uploads crashed on MySQL** — anonymous submissions passed
  `uploaded_by = 0`, violating the `media_files → users` foreign key. The
  public path now stores `NULL` (`report-sighting.php`,
  `helpers.php::store_private_upload`).
- **No media file could ever be served** — `media.php` resolved
  `BASE_PATH + storage_path`, but files physically live under
  `storage/private/…`. Multi-root resolution + path-traversal guard +
  realpath containment added; public directory photos, case photos and AI
  crops now load.
- **AI candidate crops were never registered** — `api/job_poll.php` resolved
  crops against `storage/` instead of `storage/private/`, so `media_files`
  rows were skipped. Fixed; review pages show crop images.
- **`GET /health` crashed on partial installs** — a hard `import torch`
  inside the handler turned a missing-PyTorch environment into a 500. The
  health report now degrades gracefully (`device.torch_installed: false`).
- Dead code and unused imports removed from `python-ai/main.py`.

### Added
- **Formal test suite** (`tests/`) with a master runner
  (`php tests/run_all.php` / `tests\run_all.bat`): 5 PHP suites + 6 Python
  suites + 2 integration suites = **243 automated checks** using honest
  statuses (`PASSED / FAILED / BLOCKED / NOT TESTED`).
- `documentation/PROJECT_AUDIT.md` — full code audit with findings and fixes.
- `documentation/TEST_REPORT.md` — actual run results with reasons for every
  blocked item.
- `documentation/SECURITY.md` — verified-controls section + Git hygiene.
- GitHub repository files: root `SECURITY.md`, `CONTRIBUTING.md`,
  `CHANGELOG.md`, `LICENSE` (MIT + third-party notice), expanded
  `.gitignore`, root `.env.example`.
- **GitHub Pages documentation website** (`docs/index.html`,
  `docs/assets/css/style.css`, `docs/assets/js/main.js`) — responsive landing
  page with dark/light theme, feature cards, architecture diagram, install
  steps, screenshots gallery placeholders.
- Complete professional `README.md` rewrite (badges, Mermaid architecture,
  feature tables, installation, demo accounts, AI workflow, Telegram setup,
  limitations, academic disclaimer).

### Security
- Media route hardened (traversal rejection + containment check).
- Automated token-leak scan added to the Telegram test suite
  (no BotFather-shaped token in any shipped file).

## [2.0.0] — 2026-12-24 — public portal, Telegram, V2 schema

- Public missing-person directory + case detail + no-login sighting
  submission (CAPTCHA, rate limit, consent, reference codes).
- Public "Found & Reunited" wall (human-verified + published cases only).
- Telegram public channel (MISSING_ALERT / FOUND_ALERT, dedup by unique key,
  retries, delivery log) + private family notifications (one-time linking
  codes).
- 8-state case lifecycle with history, audit trail and wall synchronization.
- Admin dashboard counters; family case submission; officer verification with
  recovery details.
- Database V2 (`findtrack.sql`, 24 tables) + additive `migration_v2.sql` with
  legacy status mapping.

## [1.0.0] — initial local deployment

- XAMPP portal (auth, RBAC, cases, sightings), Python FastAPI AI service
  (YOLO person detection, DINOv2/HOG features, similarity matching), camera
  capture, reports, Windows install/start scripts.
