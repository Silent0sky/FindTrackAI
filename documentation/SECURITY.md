# FindTrack AI - Security & Privacy Model

## Scope statement (ethical guardrails)

FindTrack AI is an **authorized missing-person assistance prototype** for an
academic demonstration. It is NOT a public surveillance system and NOT an
unrestricted biometric identification system:

- Every AI candidate is labelled **PENDING HUMAN VERIFICATION** until an
  authorized reviewer decides. No person is ever declared identified/found by
  the software.
- Similarity is a cosine visual-similarity measure, printed as a percentage
  next to the disclaimer "NOT an identity probability".
- When AI processing fails, no similarity numbers are produced at all - jobs
  fail with an error message instead of fabricated values.
- Demo data is fictional (seed_demo.sql); use only fictional or licensed
  images; never real missing-person photographs.
- Private CCTV integration is out of scope unless the owner gives explicit
  authorization; the system supports uploads and authorized browser capture.

## Network exposure

| Surface | Exposed? | Why |
|---------|----------|-----|
| Apache port 80 (portal) | yes (optionally via Cloudflare Tunnel HTTPS) | required |
| AI FastAPI :8001 | **no** - binds 127.0.0.1 only; loopback cURL from PHP | secrets stay server-side |
| MySQL :3306 | **no** - loopback only | data |
| storage\private | **no** - outside document root, no alias | media |
| config\, database\, models\, python-ai\, telegram-bot\, scripts\ | **no** - outside document root | source/secrets |
| /ai/ proxy route | same-origin only; sensitive endpoints require X-API-Key | optional direct use |

The Cloudflare quick tunnel maps ONLY http://localhost:80. Never add ingress
rules for 3306/8001.

## Authentication and sessions

- Passwords: `password_hash()` bcrypt; verified with `password_verify()`.
- Sessions: httponly + SameSite=Lax cookies, `use_strict_mode`, secure flag
  automatically when behind HTTPS (Cloudflare), session id regenerated on login.
- Login throttling: 5 failed attempts per username/IP per 15 minutes (from the
  audit log), then blocked with a clear message; every attempt audited.
- RBAC: ADMIN / INVESTIGATION_OFFICER / FAMILY_MEMBER enforced per page
  (`require_role`) and per case (`can_access_case`: admin=all, officer=assigned,
  family=linked).

## CSRF, SQL, uploads

- CSRF: per-session token required on every POST (form field or X-CSRF-Token
  header); validated centrally in `bootstrap.php`.
- SQL: PDO with `ATTR_EMULATE_PREPARES=false` - every query uses prepared
  statements with bound parameters.
- Uploads: extension + MIME (finfo) + size checks; stored under
  `storage\private\...` with 0660 perms; files NEVER inside the web root and
  NEVER in the database (metadata + sha256 only). AI crops land in
  `storage\private\ai_crops\<job>\` and become media_files rows.
- Private media streaming: `media.php` checks authentication, case-level
  authorization and kind-specific rules (candidate crops are reviewer-only
  until a decision exists) before `readfile()`. It resolves files only inside
  `storage\private` (multi-root resolution + `..` rejection + realpath
  containment check) and serves public bytes ONLY for `CASE_REFERENCE` files
  explicitly marked `is_public = 1` on a published case.
- Public sighting submissions (no login): math CAPTCHA validated with
  `hash_equals` against the session value, per-IP rate limit
  (`MAX_PUBLIC_SIGHTINGS_PER_HOUR`, default 5/hour), explicit data-processing
  consent checkbox, and a one-time submission reference code. Reports are
  stored `PENDING_REVIEW` - never auto-verified.

## AI service hardening

- `X-API-Key` (constant-time compare) on every endpoint except `GET /health`.
- Upload validation: MIME + extension + hard byte caps enforced while
  streaming to disk (Content-Length is never trusted).
- In-memory rate limiting: 90 POST requests/min/IP (HTTP 429 otherwise).
- Duration probe rejects over-long videos before any decode; frame caps bound
  GPU/RAM; `MAX_WORKERS=1` serialises GPU work.

## Telegram privacy

- Token only in `config\.env`.
- Account linking requires a single-use, 10-minute verification code created
  inside the authenticated portal.
- Notifications go only to linked, active chats; nothing is ever posted to
  public channels; Telegram's rule that bots cannot message users who never
  pressed Start is surfaced (failed deliveries store the Telegram error).
- Message content is limited to the case fields defined in the spec (case id,
  registered name, age, similarity %, location, time, source, verification
  status, portal link).

## Audit and consent

- `audit_logs` records logins, case/user/camera changes, reference uploads,
  AI result ingestion, review decisions, exports and telegram code issuance.
- `consent_records` stores explicit consent for camera capture and sighting
  submissions (checkbox required before any capture/upload).
- `camera_access_logs` records session start/end, captures and views; sessions
  require consent + an explicit Start; there is no background or hidden
  recording anywhere in the codebase.
- Family members never see unverified candidate crops (privacy-first UI).

## Public "Found & Reunited" wall (homepage)

- The public landing page exposes ONLY aggregate counters (cases reported,
  active searches, found & reunited, verified AI recognitions, verified
  sightings) and the published success wall.
- A name appears on the wall only when BOTH hold: the case status is
  `VERIFIED_FOUND` or `CLOSED` (a human decision, never an AI one) AND
  the officer kept the case published (`is_public_success = 1`, toggle on the
  case page). Entering a found state publishes; leaving it un-publishes
  automatically in `change_case_status()`.
- Wall rows expose name, case code, status, last-seen area and resolution
  date only - never photos, contact details, coordinates, reports or any
  unverified candidate data.
- Publication events are audited (`PUBLIC_WALL_TOGGLE`).
- The stats queries degrade gracefully (zeros) instead of leaking errors when
  the database is unavailable.

## Data retention / deletion

- Delete a case's media by removing `storage\private\cases\<id>\` and
  `storage\private\sightings\<id>\` then the matching rows; the prototype
  keeps everything local so retention is under your control.
- `stop.bat`/`start.bat` never touch data; uninstall = delete the folder +
  drop the database (commands in INSTALLATION.md Phase "Uninstall").

## Security verification (this release)

The controls above are enforced and verified by the shipped test suite
(`tests/`, results in `documentation/TEST_REPORT.md`):

- CSRF enforcement: 3 checks (missing / wrong / valid token) — PASSED.
- Upload hardening: genuine PNG accepted; text-as-.jpg, PHP webshell,
  oversized and fake-video uploads rejected — PASSED.
- XSS: hostile case names render escaped on the public directory — PASSED.
- Private media access control: anonymous → no bytes; unlinked family → 403;
  approved public photo served — PASSED.
- Login throttle + audit trail, RBAC guards, case-level access matrix — PASSED.
- No BotFather-shaped token in any shipped file (automated scan) — PASSED.

## Git / GitHub hygiene

- `config\.env` (contains DB password, AI API key, Telegram token) is
  excluded via `.gitignore`; only `config\.env.example` (placeholders) ships.
- `storage/private/**`, `storage/logs/*.log`, `storage/temporary/`,
  `website/uploads/*` and model weights (`models/yolo/*.pt`,
  `models/dinov2/torch_hub/`) are excluded — no real media, no logs, no
  large binaries ever reach the repository.
- The demo seed contains fictional people only; never import real
  missing-person data into a repository.
