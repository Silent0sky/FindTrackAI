# FindTrack AI

**AI-Assisted Missing Person Detection & Multi-Camera Monitoring System**

FindTrack AI lets authorized investigators register missing-person cases,
monitor USB webcams, Android phones (browser or RTSP) and IP/ONVIF cameras from
one dashboard, detect people with **YOLO**, compare them against approved
reference photos with **DINOv2 + cosine similarity**, and review every
candidate **human-in-the-loop** before any conclusion.

> 🛑 **AI similarity is not proof of identity.** The system never auto-confirms
> a match. Every candidate requires an investigator decision, and every
> decision is audit-logged.

---

## Features

- **Roles**: Super Admin · Investigation Officer · Family Member · Public
  (role-based access on every backend route and frontend page)
- **Case management**: multi-photo registration, approval workflow, statuses
  (Pending → Approved → Under Investigation → Possible Match → Found/Closed),
  search/filters, case history, archive; family contacts never public
- **AI pipeline**: YOLO person detection → DINOv2 embeddings → cosine
  similarity vs approved cases → ranked candidates → human verification;
  detection confidence and similarity stored/displayed separately; dedupe
  window; explicit "unavailable" status when models are missing (never fakes)
- **Multi-camera monitoring**: unified dashboard for USB / Android-browser /
  Android-RTSP / IP / ONVIF cameras; one isolated worker thread per camera;
  auto-reconnect with backoff; concurrency limit; MJPEG live grid (1×, 2×2,
  3×3, auto), per-camera start/pause/resume/stop, full-screen, AI toggle,
  real-time YOLO overlay boxes, LIVE/OFFLINE indicator, FPS + last-frame time
- **Public portal**: approved-cases directory, case pages, sighting submission
  with photo + CAPTCHA spam protection + flood guard, About/Contact/Privacy
- **Sighting verification queue**: evidence photo, AI triage suggestions,
  link-to-case, verify/reject with remarks, full history
- **Telegram bot**: candidate alerts (with crop image), sighting alerts,
  family-submitted case alerts, status updates to consented family contacts,
  camera-failure alerts, optional public channel publishing, delivery logs,
  test button
- **Dashboard**: real-database summary cards + Chart.js charts (daily
  detections, camera-wise, case statuses, monthly sightings) + recent activity
- **Reports**: cases, detections, sightings, verification history, camera
  uptime/errors, notification log — printable pages + CSV export
- **Security**: scrypt password hashing, CSRF tokens, login rate limiting +
  lockout, Fernet-encrypted camera credentials, file type/size/content
  validation, parameterized SQL, protected media, audit logs, `.env` secrets
- Light/dark theme, responsive layout (mobile-friendly), empty states,
  confirmations, image previews

## Tech stack

Python 3 · Flask · SQLite (WAL) · OpenCV · Ultralytics YOLOv8 ·
DINOv2 (torch.hub) · NumPy · cosine similarity · Bootstrap 5 + Chart.js
(vendored locally) · Telegram Bot API. **No paid APIs. No PHP/MySQL/FastAPI.**

---

## 1. Installation (Windows)

```bat
:: 1. Install Python 3.10+ from python.org (tick "Add Python to PATH")
:: 2. Double-click run.bat  — it will:
::    - check Python
::    - create venv\ on first run
::    - install PyTorch (CPU) + requirements.txt
::    - start the server and print the URL
```

Or manually:

```bat
python -m venv venv
venv\Scripts\activate
pip install torch torchvision --index-url https://download.pytorch.org/whl/cpu
pip install -r requirements.txt
python scripts\download_models.py   :: YOLOv8n + DINOv2 weights (~95 MB, once)
python app.py
```

Linux/macOS: same commands with `venv/bin/activate`.

Open **http://127.0.0.1:5000** — login:

| Account | Password | Note |
|---|---|---|
| `admin` | `Admin@12345` | created on first run — **change it immediately** (set `FINDTRACK_ADMIN_PASSWORD` in `.env` before first start to choose your own) |

Create investigator accounts under **Users**, family accounts self-register.

**GPU (optional):** if you have an NVIDIA GPU, install the normal
`pip install torch torchvision` (CUDA build) instead of the CPU index — the
app checks `torch.cuda.is_available()` and prints `device: cuda`; otherwise it
falls back to CPU automatically.

## 2. SQLite database

Created and schema-initialized automatically at
`database/findtrack.db` (WAL mode, foreign keys, 14 tables, migration
mechanism via `PRAGMA user_version`). Delete the file to reset the app.

## 3. Environment configuration

Copy `.env.example` → `.env` and edit (all optional; documented inline):
secret key, admin password, AI device, thresholds, camera limits, retention,
Telegram credentials. `.env` is never committed.

## 4. Model weights

See **models/README.md** / `docs/AI_MODEL_SETUP.md`. Short version:
`python scripts/download_models.py` — needs internet once; afterwards fully
offline. Without weights the UI shows explicit `failed`/`disabled` states and
produces no AI results (nothing is fabricated).

## 5. Cameras

Full guide: **docs/CAMERA_SETUP.md**. Summary:

| Type | How it connects |
|---|---|
| USB Webcam | device index, detected via "Detect webcams" |
| Android Browser | phone opens `/monitoring/mobile`, enters a device token, frames stream to the server (multiple phones supported) |
| Android RTSP | phone runs an RTSP streamer app (the normal camera app does NOT provide RTSP); add its `rtsp://…` URL |
| IP / ONVIF | RTSP URL or IP+port+path+credentials; ONVIF WS-Discovery + GetStreamUri supported, manual add always possible |

Every camera gets its own worker thread with automatic reconnection; a failed
camera never affects the others. RTSP ports must never be exposed to the
internet.

## 6. Telegram notifications

1. Create a bot with **@BotFather** → copy the token.
2. Get your chat ID (e.g. send the bot a message, then check
   `https://api.telegram.org/bot<TOKEN>/getUpdates`).
3. Admin → **Telegram Alerts** → paste token + chat ID → configure which
   alerts fire → **Send test**.
4. Add extra recipients (investigators, verified family chats, public channel).

Family notifications are sent **only** to verified, consented family contacts
(consent toggle on each case). Delivery success/failure is logged per message.

## 7. Local HTTPS for Android browser camera

Phone browsers only grant camera access in a **secure context** (HTTPS or
localhost). For LAN testing with a phone:

```bat
:: one-time (in the activated venv)
pip install pyopenssl
```

then run the HTTPS dev server instead of `python app.py`:

```bat
python scripts\run_https_dev.py
```

which serves **https://\<PC-IP\>:5000** with an ad-hoc self-signed certificate
(the phone will show a certificate warning — accept it; this is for local
development only). Also set `FINDTRACK_HTTPS=1` in `.env` so session cookies
get the Secure flag. On the phone open `https://<PC-IP>:5000/monitoring/mobile`.
The production-safe alternative is a real certificate (e.g. a local CA or a
reverse proxy) — do not expose this dev server directly to the internet.

The script exists in `scripts/run_https_dev.py`; if you prefer plain HTTP,
note the phone page will explicitly tell you why the camera cannot start.

## 8. Firewall / network troubleshooting

- Allow inbound TCP **5000** (web + phone frames) in Windows Defender Firewall
  for Python/private networks.
- Server and cameras must be on the same reachable network — **Wi-Fi client
  isolation must be OFF**; router "guest" networks usually isolate devices.
- RTSP: allow outbound to camera port 554 (or the phone streamer's port, often
  8080). Test with the **Test connection** button, which reports a specific
  reason (URL, credentials, firewall, path).
- ONVIF discovery uses UDP multicast 239.255.255.250:3702 — it does not work
  across VLANs or multicast-blocking networks; add cameras manually then.

## 9. Running & stopping

- Start: `run.bat` (or `python app.py`). The console prints the URL; `Ctrl+C`
  stops the server and shuts down all camera workers cleanly.
- The app binds `0.0.0.0:5000` for LAN device access — keep it on a private
  network; do not port-forward it to the internet.

## 10. Tests

```bat
python -m pytest tests\ -q
```

58 automated tests (auth/RBAC/CSRF, cases, uploads, approval, sightings,
verification, AI math + availability, camera workers, Telegram handling, DB
integrity, upload security). See **docs/TESTING_REPORT.md** for results,
including what was verified end-to-end here and which checks need real
hardware.

## 11. Project structure

```
FindTrackAI/
├── app.py                  # app factory, blueprint registration, camera autostart
├── config.py               # env-driven configuration
├── requirements.txt  .env.example  run.bat  README.md
├── database/
│   ├── schema.sql          # 14 tables, FKs, indexes
│   ├── db.py               # helpers, WAL, init + migrations (user_version)
│   └── migrations/
├── modules/                # Flask blueprints (one per feature)
│   ├── auth.py  missing_persons.py  public_portal.py  sightings.py
│   ├── ai_detection.py  camera_manager.py  multi_camera.py
│   ├── verification.py  telegram_bot.py  reports.py  admin.py
│   └── utils.py  dashboard.py
├── ai/
│   ├── yolo_detector.py    # Stage 1
│   ├── feature_extractor.py# Stage 2 (DINOv2)
│   ├── similarity.py       # Stage 3 (cosine)
│   ├── pipeline.py         # orchestration + dedupe + persistence
│   └── model_loader.py     # availability registry (explicit states)
├── camera/
│   ├── usb_camera.py  browser_camera.py  rtsp_camera.py  ip_camera.py
│   ├── onvif_discovery.py  # WS-Discovery + minimal ONVIF SOAP client
│   ├── camera_worker.py    # one isolated thread per camera
│   └── manager.py          # registry, limits, autostart, status
├── templates/  static/     # Bootstrap 5 + Chart.js (vendored), dark/light
├── uploads/                # missing_persons/ detections/ sightings/
├── models/                 # weights (downloaded) + README
├── scripts/download_models.py  scripts/run_https_dev.py
├── logs/                   # findtrack.log
└── tests/                  # pytest suite (58 tests)
```

## 12. Usage walkthrough (demo script)

1. Login as `admin` → **Users** → create an investigator account.
2. **Missing Persons → Register Case** (photos + details) → open the case →
   **Approve** (publishes + computes embeddings).
3. **Camera Management** → add a USB webcam → **Start** (or add a phone).
4. **Live Monitoring** → grid shows real video with YOLO boxes and LIVE/FPS.
5. When someone is detected with similarity ≥ threshold → candidate appears
   in **Verification** → investigator verifies/rejects with remarks → case
   moves to *Possible Match* on verify; Telegram alert fired if configured.
6. Public portal (`/`): browse approved cases, submit a sighting (CAPTCHA) →
   appears in **Public Sightings** → review → verify/reject (audited).
7. **Reports** → open any report → print or export CSV.

## 13. Troubleshooting

| Problem | Fix |
|---|---|
| `AI LIMITED` banner on dashboard | weights missing — run `scripts/download_models.py`; the banner lists the exact reason |
| YOLO/DINO load error in log | delete the bad weights file, re-download; check disk space |
| Camera card red `ERROR` | read the message on the card; use **Test connection**; check firewall/isolation |
| Phone camera won't start | use HTTPS (§7) or open from the PC itself; allow the permission |
| No candidates although faces look similar | thresholds too high, or DINOv2 not loaded, or case not approved; check dashboard banner + case **Re-embed** |
| Too many Telegram failures | check token/chat id with **Send test**; check internet; see delivery log |
| Forgot admin password | delete `database/findtrack.db` (resets everything) or use another super admin (Users → Reset PW) |
| Port already in use | change the port at the bottom of `app.py` or stop the other app |

---

FindTrack AI — BCA final-year project. Local deployment, free/open components
only. Design limitation by intent: assist investigators, never replace human
identity decisions.
