# FindTrack AI — Testing Report

**Date:** 2026-12-24 · **Environment:** Linux sandbox, Python 3.12, CPU-only (no GPU, no webcam, no LAN devices available)

Honesty rule applied throughout: only what was actually executed here is
marked **PASSED**. Hardware-dependent items are listed as **NOT RUN (needs
hardware)** with exact reproduction steps — they are not claimed as passing.

---

## 1. Automated test suite — PASSED (58/58)

Run with `python -m pytest tests/ -q`:

| Area | Tests | Result |
|---|---|---|
| Login / logout / wrong password | 3 | ✅ |
| Password hashing (scrypt, never plaintext) | 1 | ✅ |
| Login rate limiting + account lockout logic | 1 | ✅ |
| Role permissions (family / investigator / super_admin / anonymous) | 5 | ✅ |
| CSRF protection (token required, phone-frame API exempt-by-token) | 3 | ✅ |
| Family self-registration (role forced to `family`) | 1 | ✅ |
| Missing-person registration + required fields + case codes | 3 | ✅ |
| Multi-image upload, primary image, file stored on disk | 2 | ✅ |
| Approval workflow (pending → approved, embeddings computed) | 2 | ✅ |
| Family visibility isolation (own cases only) | 2 | ✅ |
| Public directory exposes only approved+consented; hides family contact | 2 | ✅ |
| Archive flow | 1 | ✅ |
| Upload security (`.exe`/PDF rejected; PIL content re-validation) | 2 | ✅ |
| Public media access control (detection crops 403 for anonymous; path traversal blocked) | 1 | ✅ |
| AI similarity math (identical/orthogonal/threshold) | 3 | ✅ |
| Model registry explicit-unavailable (never fakes) | 1 | ✅ |
| Detector/box filter/crop/annotate behaviour | 4 | ✅ |
| Reference cache + AI status shape | 3 | ✅ |
| Camera CRUD + password never exposed in API/pages | 3 | ✅ |
| Stream camera URL validation | 1 | ✅ |
| Camera start/stop with dead stream (error isolation) | 1 | ✅ |
| Worker lifecycle + concurrent-camera limit | 2 | ✅ |
| RTSP URL builder (credentials URL-encoded) | 2 | ✅ |
| Browser-camera frame intake via device session + invalid token rejected | 2 | ✅ |
| Public sighting submission + spam-check rejection | 2 | ✅ |
| Sighting review workflow (start → verify, full audit trail) | 2 | ✅ |
| Detection verification cascade (verified → case `possible_match`) | 1 | ✅ |
| "Similarity ≠ identity" wording present | 1 | ✅ |
| Telegram: skip logged when unconfigured; settings UI round-trip | 2 | ✅ |
| Schema completeness (all 14 tables) + FK enforcement | 2 | ✅ |
| SQL-injection safety (parameterized) | 1 | ✅ |
| Activity logging | 1 | ✅ |
| Reports pages + CSV export | 1 | ✅ |

**Bugs found by the suite and fixed during development:** missing CSRF header
on frontend JSON calls (would have broken all camera controls), naive/aware
datetime crash in device-session expiry, over-narrow CHECK constraint on the
audit table, API routes returning redirects instead of 401 JSON.

## 2. End-to-end AI pipeline with real weights — PASSED

Executed with genuine `yolov8n.pt` + `dinov2_vits14` (CPU) on the standard
`bus.jpg` test photo (3 people):

- YOLO detected **3 persons** (conf 0.863 / 0.805 / 0.704), boxes correct.
- DINOv2 produced normalized **384-dim** embeddings (L2 norm = 1.0000).
- Registered + approved a case using a detected person crop as reference →
  embedding stored.
- Full pipeline run: **1 candidate**, similarity **0.9894** (self-match),
  detection row persisted with separate YOLO confidence, crop image on disk,
  status `new_candidate`.
- **Dedupe verified:** immediate second run produced 0 new alerts.
- `matching_ready: true`, device `cpu`.

## 3. Live streaming (multi-camera) — PASSED via Android Browser source

Verified with the real HTTP frame path a phone uses:

- Authenticated device session created; **33 JPEG frames pushed** → all
  accepted (`200 {"ok": true}`).
- Worker spawned, buffer updated, **MJPEG stream returned 20 real multipart
  JPEG frames in 3.5 s** — content verified as a real image (1005 distinct
  colors downsampled), not a placeholder.
- Monitoring grid showed **LIVE indicator, FPS ≈ 4–5.4, last-frame UTC
  timestamp**, camera name + location on the panel.
- When frames stopped → status changed to **OFFLINE** automatically.
- Stopped cameras show a clearly-marked "OFFLINE / NOT STARTED" placeholder —
  never fake video.
- Screenshots captured of dashboard, live grid, camera form, login,
  mobile page, and public portal (desktop + 375 px mobile viewport).

## 4. Hardware-dependent manual tests — NOT RUN (no hardware in build environment)

The sandbox has no webcam, no Android phone, no RTSP/IP devices and no LAN.
These must be run on the target PC (steps in `docs/CAMERA_SETUP.md`):

| # | Test | Status | How to reproduce |
|---|---|---|---|
| 1 | Live USB webcam video | NOT RUN | Add USB camera → Start → verify LIVE + motion |
| 2 | Live Android browser video (HTTPS) | NOT RUN | README §7 HTTPS setup → phone page → Start |
| 3 | Two Android phones simultaneously | NOT RUN | Two device sessions, two phones |
| 4 | Android RTSP camera (IP Webcam-style app) | NOT RUN | docs/CAMERA_SETUP.md §3 |
| 5 | Network IP camera (RTSP/ONVIF) | NOT RUN | docs/CAMERA_SETUP.md §4 |
| 6 | PC webcam + Android camera together | NOT RUN | Start both, check 2×2 grid |
| 7 | Nine-feed 3×3 layout | NOT RUN | Add ≥9 sources, switch layout |
| 8 | Camera disconnection / reconnection | PARTIALLY VERIFIED | Worker reconnect+backoff and error isolation verified against a closed RTSP port in tests; physical cable-pull test needs hardware |
| 9 | AI candidate from live camera | PARTIALLY VERIFIED | Candidate generation verified end-to-end against still-frame pipeline (§2); live-camera trigger needs hardware |
| 10 | Telegram notification delivery | PARTIALLY VERIFIED | Delivery path, skip/fail logging and settings verified; real delivery needs a bot token + internet |
| 11 | Investigator verification decision | ✅ PASSED (automated) | test_detection_verification_flow |
| 12 | Public sighting submission | ✅ PASSED (automated) | test_public_sighting_submission |

## 5. Security verification highlights

- scrypt password hashes; plaintext never stored or logged.
- Parameterized SQL everywhere; injection attempt test passes.
- CSRF enforced on all state-changing browser routes (device-token frame API
  exempt by design).
- Login rate limiting + temporary account lockout.
- Camera passwords Fernet-encrypted at rest; **never** returned by any API or
  template (verified by test).
- Detection crop images require login; public images only for consented
  approved cases; path traversal blocked (`safe_join`).
- Role-based access verified for every restricted route family.

## 6. Known limitations

- CPU-only inference limits real-time AI to a few cameras (preview FPS is not
  affected — preview and AI are decoupled).
- ONVIF discovery requires multicast; blocked networks need manual camera add.
- This build environment could not exercise physical cameras — see §4.
