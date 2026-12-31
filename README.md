<p align="center">
  <img src="docs/assets/readme-banner.svg" alt="FindTrack AI — AI-assisted missing-person case management and camera monitoring" width="100%">
</p>

<p align="center">
  <img src="docs/assets/readme-features.svg" alt="Pastel overview cards for case management, AI assistance, camera monitoring, investigator review, the public portal, notifications, reports, and the application interface." width="100%">
</p>

<p align="center">
  <img src="docs/assets/readme-guide.svg" alt="Pastel project guide showing the AI workflow, local setup, model files, camera sources, database groups, project folders, and responsible-use principles." width="100%">
</p>

## Screenshots from the running application

<p align="center"><em>Real browser captures from a local app run with an isolated, empty database. No real case or sighting records are shown.</em></p>

<p align="center">
  <img src="docs/screenshots/public-portal.png" alt="FindTrack AI public portal homepage running in a browser" width="100%">
</p>
<p align="center"><strong>Public portal</strong></p>

<details>
  <summary>View public, investigator, monitoring, and admin screens</summary>
  <h3>Public portal and staff access</h3>
  <p align="center">
    <img src="docs/screenshots/case-directory.png" alt="Public missing-person case directory with search and an empty state" width="100%">
  </p>
  <p align="center"><strong>Public case directory</strong></p>
  <p align="center">
    <img src="docs/screenshots/sighting-form.png" alt="Public sighting submission form running in the application" width="100%">
  </p>
  <p align="center"><strong>Submit a sighting</strong></p>
  <p align="center">
    <img src="docs/screenshots/staff-sign-in.png" alt="Responsive FindTrack AI staff sign-in page" width="100%">
  </p>
  <p align="center"><strong>Staff sign-in</strong></p>

  <h3>Case management and review</h3>
  <p align="center">
    <img src="docs/screenshots/case-management.png" alt="Investigator missing-person case directory with search and status filters" width="100%">
  </p>
  <p align="center"><strong>Case management</strong></p>
  <p align="center">
    <img src="docs/screenshots/case-registration.png" alt="Investigator case registration form with private family-contact and photo fields" width="100%">
  </p>
  <p align="center"><strong>Register a case</strong></p>
  <p align="center">
    <img src="docs/screenshots/sighting-review.png" alt="Investigator public-sighting review queue" width="100%">
  </p>
  <p align="center"><strong>Sighting review</strong></p>
  <p align="center">
    <img src="docs/screenshots/ai-detections.png" alt="AI detection records with status filters and separate YOLO and similarity columns" width="100%">
  </p>
  <p align="center"><strong>AI detection records</strong></p>
  <p align="center">
    <img src="docs/screenshots/verification-queue.png" alt="Human candidate verification queue with review states and responsible-use notice" width="100%">
  </p>
  <p align="center"><strong>Candidate verification</strong></p>

  <h3>Camera monitoring and reporting</h3>
  <p align="center">
    <img src="docs/screenshots/camera-management.png" alt="Camera management list with an empty state" width="100%">
  </p>
  <p align="center"><strong>Camera management</strong></p>
  <p align="center">
    <img src="docs/screenshots/live-monitoring.png" alt="Live camera monitoring controls and empty camera grid" width="100%">
  </p>
  <p align="center"><strong>Live monitoring</strong></p>
  <p align="center">
    <img src="docs/screenshots/reports-overview.png" alt="Reports and CSV export options for cases, detections, sightings, verification, cameras, and notifications" width="100%">
  </p>
  <p align="center"><strong>Reports and exports</strong></p>

  <h3>Administration</h3>
  <p align="center">
    <img src="docs/screenshots/admin-dashboard.png" alt="FindTrack AI admin dashboard with case, review, detection, sighting, and camera summaries" width="100%">
  </p>
  <p align="center"><strong>Admin dashboard</strong></p>
  <p align="center"><em>This dashboard capture uses an empty isolated database. AI is marked limited because model weights and a compatible runtime are not configured in the capture environment.</em></p>
  <p align="center">
    <img src="docs/screenshots/user-management.png" alt="Super-admin user-management page with create-user form and user list" width="100%">
  </p>
  <p align="center"><strong>User management</strong></p>
  <p align="center">
    <img src="docs/screenshots/telegram-alerts.png" alt="Telegram notification settings, rules, recipients, and delivery log" width="100%">
  </p>
  <p align="center"><strong>Telegram alerts</strong></p>
</details>

<details>
  <summary>Open the full documentation: setup, configuration, database tables, project files, tests, and troubleshooting</summary>

<p align="center">
  <img src="https://img.shields.io/badge/Python-3.10%2B-6653A6?style=flat-square&logo=python&logoColor=white" alt="Python 3.10 or newer">
  <img src="https://img.shields.io/badge/Flask-3.0%2B-3C3655?style=flat-square&logo=flask&logoColor=white" alt="Flask 3.0 or newer">
  <img src="https://img.shields.io/badge/Database-SQLite-55BFA0?style=flat-square&logo=sqlite&logoColor=white" alt="SQLite">
  <img src="https://img.shields.io/badge/License-MIT-FF9B83?style=flat-square" alt="MIT License">
</p>

<p align="center">
  <strong>AI-assisted case management, camera monitoring, and sighting review — with a human investigator making every decision.</strong>
</p>

> **Responsible-use notice:** AI similarity is not proof of identity. FindTrack AI does not automatically confirm a person as a match. Every candidate must be reviewed by an authorized investigator.

## What FindTrack AI does

FindTrack AI is a Flask application for authorized missing-person investigation workflows. It combines case records, reference photos, camera feeds, AI-assisted candidate ranking, public sighting submissions, and investigator review in one application.

| Area | Capabilities |
|---|---|
| Cases and users | Role-based access for super admins, investigators, and family members; case registration, multiple reference photos, review/approval, status tracking, search, and archive |
| AI assistance | YOLOv8 person detection, DINOv2 visual embeddings, similarity ranking against approved cases, duplicate-alert suppression, and visible model availability |
| Camera monitoring | USB webcams, Android browser cameras, Android RTSP sources, IP cameras, and ONVIF discovery; live MJPEG views and isolated camera workers |
| Human review | Candidate and public-sighting queues, investigator decisions and remarks, linked records, and audit history |
| Public portal | Approved cases and consent-controlled details, plus public sighting submissions with spam protections |
| Notifications | Optional Telegram alerts and delivery logs, with administrator configuration and a test action |
| Dashboard and reports | Database-backed summaries, charts, recent activity, printable reports, and CSV export |
| Interface | Responsive **Pastel Neo-brutalist** design with lavender, mint, peach, sky-blue surfaces, dark outlines, and offset shadows |

### AI workflow

```text
Camera frame
   → YOLOv8 person detection
   → DINOv2 feature embedding
   → cosine-similarity ranking against approved reference photos
   → candidate record and optional alert
   → investigator review (required)
```

Detection confidence and visual similarity are retained as separate values. Similarity can change with clothing, lighting, pose, image quality, and camera angle; it is not an identity probability. See [AI Model Setup](docs/AI_MODEL_SETUP.md) for pipeline behavior and threshold notes.

## Quick start (Windows)

### Requirements

- Windows 10/11 and Python 3.10 or newer on `PATH`
- Internet access for first-run package installation; model downloads are optional
- A few GB of free disk space for Python packages, model weights, and uploaded evidence

### One-command launch

```powershell
python app.py
```

On first launch, FindTrack AI creates the project `venv`, installs CPU PyTorch and the packages in `requirements.txt`, checks the web runtime, initializes the SQLite database, and starts the server. Later launches reuse the environment; installation reruns only when requirements change or a required web dependency fails its check. First-run package installation needs internet and can take several minutes. Use Python 3.10+ on `PATH`.

If Windows cannot load PyTorch's native DLL, the web app still starts with AI marked unavailable; install the Visual C++ runtime as described in [Troubleshooting](#common-troubleshooting).

New environments use CPU PyTorch for compatibility. If you want NVIDIA CUDA, install the matching PyTorch build into `venv` after the first setup; see the [official PyTorch installation selector](https://pytorch.org/get-started/locally/).

### Optional: configure secrets before first launch

```powershell
Copy-Item .env.example .env
```

Edit `.env` and replace `FINDTRACK_SECRET_KEY` with a long random value and `FINDTRACK_ADMIN_PASSWORD` with a unique password. The example file's initial admin password is `Admin@12345`; do not keep that default on a real installation. The first run creates the `admin` account using the configured password.

Generate a secret key with:

```powershell
python -c "import secrets; print(secrets.token_hex(32))"
```

Keep `.env` and `instance/cred.key` private. Do not commit credentials, real camera URLs/passwords, bot tokens, or personal case data.

### Optional: get the AI model weights

Model weights are **not** downloaded automatically. The application starts without them, but AI detection/matching reports unavailable until you install the files. Choose one method:

```powershell
python scripts\download_models.py
```

Or start the app, sign in as a super admin, and use the Dashboard's AI model controls to download missing weights. Downloads are saved to the configured model paths; the default paths are in `models/`. See [models/README.md](models/README.md) for file names, sources, and manual setup.

The first DINOv2 initialization may also need internet access to cache its model code. After the required files and code are cached, inference can run offline. `run.bat` is a Windows shortcut that calls the same `python app.py` bootstrap.

Open **http://127.0.0.1:5000** after startup.

> The development server binds to `0.0.0.0:5000` for local-network camera access. Keep it on a trusted private network; do not port-forward it or expose it directly to the public internet.

Open **Connection** from the workspace menu to see local AI model status and the Render demo link. The local laptop is the primary workspace; Render is a separate demo with no data or model sync.

## Deploy a demo on Render

This repository includes a Render Blueprint for a **free demo**:

1. In the Render Dashboard, choose **New → Blueprint** and connect this GitHub repository.
2. Keep the `main` branch selected. When prompted, enter a strong value for `FINDTRACK_ADMIN_PASSWORD`.
3. Deploy the Blueprint and open the generated `onrender.com` URL. Sign in as `admin` with the password you supplied.

The free service can spin down when idle, so it is **not always on**. Its filesystem is temporary: the SQLite database and uploaded images can be lost on restart or redeploy. Use demo data only; do not store real case details, photos, or credentials there. AI inference dependencies and model weights are not included in this lightweight deployment, and local camera hardware is not available to the hosted service.

For continuous availability and persistent data, use a paid Render service with persistent storage and review the application's privacy, access-control, backup, and operational requirements before storing sensitive information.

## Configuration

Copy `.env.example` to `.env`. The settings below are the most commonly changed; additional options and defaults are documented in the example file.

| Variable | Purpose |
|---|---|
| `FINDTRACK_SECRET_KEY` | Flask session signing secret; set a unique random value |
| `FINDTRACK_ADMIN_PASSWORD` | Password for the initial `admin` account |
| `FINDTRACK_DB` | Optional SQLite database file path; default is `database/findtrack.db` |
| `FINDTRACK_AI_DEVICE` | `auto`, `cpu`, or `cuda`; `auto` uses CUDA only when available |
| `FINDTRACK_YOLO_WEIGHTS` | Optional override for the YOLO weights path |
| `FINDTRACK_DINO_WEIGHTS` | Optional override for the DINOv2 weights path |
| `FINDTRACK_RENDER_DEMO_URL` | Render demo URL shown on the local Connection page; defaults to this project's Render service |
| `FINDTRACK_MATCH_THRESHOLD` / `FINDTRACK_ALERT_THRESHOLD` | Similarity thresholds for candidate creation and alerts; tune on your own data |
| `FINDTRACK_MAX_CAMERAS` | Maximum concurrently managed cameras |
| `FINDTRACK_RETENTION_DAYS` | Detection-evidence retention period; `0` keeps evidence indefinitely |
| `FINDTRACK_TELEGRAM_BOT_TOKEN` / `FINDTRACK_TELEGRAM_INVESTIGATOR_CHAT_ID` | Optional Telegram integration; can also be configured in the admin UI |
| `FINDTRACK_CRED_KEY` | Optional camera-credential encryption key; otherwise generated under `instance/` |

Changing the model path variables does not move existing weight files. Place or download each file at the path configured for that model.

## Model files and availability

| File | Model | Used for |
|---|---|---|
| `yolov8n.pt` | YOLOv8-nano | Person detection and bounding boxes |
| `dinov2_vits14_pretrain.pth` | DINOv2 ViT-S/14 | Visual feature embeddings and case comparison |

The Dashboard reports each model's load state and device. Missing or unloadable models are shown as unavailable; the app does not fabricate detections or candidates. Downloading weights does **not** install or repair Python packages. In particular, a PyTorch error such as `DLL load failed while importing _C` is a Python/Torch runtime problem, not a missing weights file. Check that the intended virtual environment is active and install a compatible PyTorch build.

For detailed setup and troubleshooting, see [AI Model Setup](docs/AI_MODEL_SETUP.md) and [Model Weights](models/README.md).

## Camera setup

| Source | Connection |
|---|---|
| USB webcam | Select a detected device index in Camera Management |
| Android browser camera | Create a device session, then open `/monitoring/mobile` on the phone; use HTTPS for LAN camera permission |
| Android RTSP camera | Use a compatible RTSP-streaming app and enter its RTSP URL |
| IP / ONVIF camera | Add an RTSP URL manually or use ONVIF discovery on a LAN that permits multicast |

Each camera has its own worker and reconnect handling, so an unavailable feed should not stop other cameras. Only connect cameras you are authorized to monitor. Never expose RTSP ports to the public internet.

See the complete [Camera Setup Guide](docs/CAMERA_SETUP.md), including Android HTTPS, network requirements, and troubleshooting.

## Telegram notifications

1. Create a bot with Telegram's `@BotFather`.
2. For a one-time Render setup, add `FINDTRACK_TELEGRAM_BOT_TOKEN`, `FINDTRACK_TELEGRAM_INVESTIGATOR_CHAT_ID`, and any channel settings below under the Render service's **Environment** page. The environment token is authoritative when set; other environment values are fallbacks for empty Admin settings. These values remain available after a redeploy. Never paste the token into chat or commit it.
3. You can still configure values in **Admin → Telegram Alerts**; a blank token field keeps the saved token. Tokens are never sent back to the page.
4. Select the events to receive and use the built-in test action.
5. Review message delivery results in the notification logs.

Users can message the bot with `/start` to receive a welcome and their chat ID. The **Show Chat ID** menu button or `/id` command displays it again.

For public updates, create a Telegram channel, add the bot as an administrator with permission to post, and configure its channel ID and public username in **Admin → Telegram Alerts** or with `FINDTRACK_TELEGRAM_CHANNEL_ID` and `FINDTRACK_TELEGRAM_CHANNEL_USERNAME`. Set the public app URL with `FINDTRACK_TELEGRAM_PUBLIC_APP_URL` if needed; otherwise Render uses `RENDER_EXTERNAL_URL`. Enable **Publish approved notices to public channel** (or set `FINDTRACK_TELEGRAM_CHANNEL_PUBLISH_ENABLED=1`). Cases are posted only after approval and with public-directory consent; the login page and the bot's **Join Channel** action link to the configured channel. Telegram bots cannot find users by phone number, so individuals must start the bot or join the channel to receive updates.

Family notifications are limited to verified, consented contacts. Treat bot tokens and chat identifiers as secrets.

## Database tables

SQLite is initialized automatically from [`database/schema.sql`](database/schema.sql). The schema contains these 14 application tables:

| Table | Stores |
|---|---|
| `users` | User accounts, password hashes, and roles |
| `missing_persons` | Case records, status, and consent-related fields |
| `missing_person_images` | Reference images associated with cases |
| `cameras` | Camera configuration and connection metadata |
| `camera_status_logs` | Camera status changes and errors |
| `sightings` | Public or investigator-submitted sighting records |
| `detections` | AI candidate detections, scores, and evidence references |
| `ai_embeddings` | Visual feature vectors for approved reference images |
| `verification_records` | Investigator review decisions and remarks |
| `telegram_accounts` | Configured Telegram recipients and account links |
| `notification_logs` | Notification attempts and delivery status |
| `activity_logs` | Auditable user and system activity |
| `device_sessions` | Authenticated Android browser-camera sessions |
| `system_settings` | Runtime-adjustable application settings |

Database migrations are in [`database/migrations/`](database/migrations/). The database file is created locally and can be relocated with `FINDTRACK_DB`; it is runtime data, not a source file to commit or share.

## Project map

| Path | Responsibility |
|---|---|
| [`app.py`](app.py), [`bootstrap.py`](bootstrap.py), [`config.py`](config.py) | One-command dependency bootstrap, Flask application setup, and configuration |
| [`modules/`](modules/) | Authentication, cases, cameras, detection APIs, dashboard, sightings, verification, reports, Telegram, and admin routes |
| [`ai/`](ai/) | Model loading, YOLO detection, DINOv2 feature extraction, similarity, and pipeline orchestration |
| [`camera/`](camera/) | USB/browser/RTSP inputs, ONVIF discovery, camera workers, and lifecycle management |
| [`database/`](database/) | SQLite access, schema, and versioned migrations |
| [`templates/`](templates/), [`static/`](static/) | Flask pages, shared Pastel Neo-brutalist CSS, JavaScript, and locally bundled UI libraries |
| [`models/`](models/) | Model setup instructions; weight files are downloaded separately |
| [`scripts/`](scripts/) | Model downloader and local HTTPS development server |
| [`tests/`](tests/) | Pytest coverage for authentication, AI, cameras, cases, and workflows |
| [`docs/`](docs/) | AI and camera guides, test report, README artwork, and real application screenshots |
| `uploads/`, `logs/`, `instance/` | Local runtime evidence, logs, and generated credential key; keep private |

Important feature modules include `modules/auth.py`, `modules/missing_persons.py`, `modules/camera_manager.py`, `modules/multi_camera.py`, `modules/ai_detection.py`, `modules/verification.py`, `modules/sightings.py`, `modules/reports.py`, `modules/telegram_bot.py`, and `modules/dashboard.py`.

## Run the tests

From the activated virtual environment:

```powershell
python -m pytest tests -q
```

Tests use isolated test databases and do not require live cameras or Telegram credentials. Physical camera feeds, real Telegram delivery, and hardware-specific GPU behavior require separate manual checks. [`docs/TESTING_REPORT.md`](docs/TESTING_REPORT.md) is a dated validation snapshot; run the command above for the current test result.

## Common troubleshooting

| Symptom | What to check |
|---|---|
| Dashboard says a model is unavailable | Check its displayed reason, confirm the expected file exists at the configured path, then use the model download or retry action |
| `DLL load failed while importing _C` | The app will start with AI unavailable. On Windows, install the Microsoft [Visual C++ Redistributable x64](https://aka.ms/vs/17/release/vc_redist.x64.exe), then rerun `python app.py`; model weights alone cannot fix a Torch DLL error |
| No candidates appear | Confirm YOLO and DINOv2 are loaded, the case is approved and has reference embeddings, and thresholds are suitable for your images |
| Phone cannot start its camera | Phone browsers require a secure context; use HTTPS for LAN access, allow camera permission, and check that phone and server can reach each other |
| Camera remains offline | Use Camera Management's connection test; check stream URL, credentials, firewall, camera availability, and Wi-Fi client isolation |
| Telegram test fails | Recheck the bot token and chat ID, confirm the bot can message that chat, and inspect notification logs |
| Port 5000 is already in use | Stop the other local service using the port before starting FindTrack AI |

For phone-camera HTTPS development, run `python scripts\run_https_dev.py` from the virtual environment and set `FINDTRACK_HTTPS=1`. The development certificate is self-signed; do not use this development server as a public production endpoint.

## License

This project is distributed under the [MIT License](LICENSE). Third-party libraries, YOLO/Ultralytics, and DINOv2 code or weights are subject to their own licenses and usage terms; review those before redistribution or deployment. See the [license file](LICENSE).

</details>
