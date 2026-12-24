<div align="center">

<img src="docs/assets/banner.svg" alt="FindTrack AI - Missing Person Sighting Assistance System" width="100%">

<br>

![PHP](https://img.shields.io/badge/PHP-8.2%2B-777BB4?logo=php&logoColor=white)
![Python](https://img.shields.io/badge/Python-3.11%20%7C%203.12-3776AB?logo=python&logoColor=white)
![MySQL](https://img.shields.io/badge/MySQL%20%2F%20MariaDB-4479A1?logo=mysql&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-009688?logo=fastapi&logoColor=white)
![PyTorch](https://img.shields.io/badge/PyTorch-CPU%20%2F%20CUDA-EE4C2C?logo=pytorch&logoColor=white)
![Bootstrap](https://img.shields.io/badge/Bootstrap-5-7952B3?logo=bootstrap&logoColor=white)
![License](https://img.shields.io/badge/License-MIT-green)
![Status](https://img.shields.io/badge/Status-Academic%20prototype-orange)

**BCA Final Year Project** · Runs locally · No paid APIs

[Features](#-features) · [How it works](#-how-it-works) · [Quick start](#-quick-start) · [Testing](#-testing) · [Security](#-security-and-privacy) · [Docs](#-documentation)

</div>

---

## 📖 Overview

When a person goes missing, photos and sightings arrive through calls and chat groups, and useful leads get lost. **FindTrack AI** keeps the whole process in one place: families register a case, citizens report sightings, a local AI engine suggests visually similar candidates, and an authorized officer verifies them.

> [!IMPORTANT]
> A similarity score means that two images **look alike**. It does **not** prove identity. The software never marks a person as found by itself; only a human reviewer can.

## ✨ Features

| | Feature | What it does |
|:-:|---|---|
| 📁 | **Case management** | 8-stage case lifecycle with status history and audit log |
| 🌐 | **Public directory** | Search published cases by name, city or case ID |
| 📸 | **Sighting reports** | Photo or video upload without an account, with CAPTCHA, consent and rate limit |
| 🎥 | **Camera capture** | Browser webcam capture with consent and session tracking |
| 🧠 | **AI matching** | YOLOv8 person detection and DINOv2 similarity (HOG fallback) |
| ✅ | **Human verification** | Officers verify or reject every candidate |
| 📣 | **Telegram** | Public missing/found alerts and private family notifications |
| 🗺️ | **Timeline and map** | Verified sightings on OpenStreetMap using Leaflet |
| 🏆 | **Found & Reunited** | Public page of human-verified, published results |
| 📊 | **Reports** | Dashboards and CSV export |

### 👥 User roles

| Role | Can do |
|---|---|
| **Administrator** | Manage users, cases, cameras, Telegram settings and publishing |
| **Investigation Officer** | Review assigned cases, sightings and AI candidates |
| **Family Member** | Submit a case, follow its status, link Telegram |
| **Public visitor** | Browse published cases and report a sighting |

## 🏗 How it works

```mermaid
flowchart LR
    U["Public / Family / Officer<br/>Browser"] --> W["PHP + Apache"]
    W <--> DB[("MySQL")]
    W -- "localhost + API key" --> AI["FastAPI service<br/>:8001"]
    AI --> Y["YOLOv8<br/>detect persons"] --> D["DINOv2 / HOG<br/>compare"]
    D --> R["Candidates<br/>PENDING REVIEW"]
    R --> H{"Human<br/>verification"}
    H -- Verified --> T["Telegram alerts"]
    H -- Rejected --> S["Search continues"]
```

<details>
<summary><b>AI pipeline in detail</b></summary>

1. Approved reference photos are indexed for the case.
2. An uploaded sighting passes a sharpness and brightness check.
3. YOLOv8 detects people and crops them (video is sampled into frames).
4. DINOv2 creates feature vectors; OpenCV HOG is used if DINOv2 is unavailable.
5. Cosine similarity ranks the candidates. `SIMILARITY_THRESHOLD=0.55` only highlights them.
6. An officer makes the decision. If the models are unavailable, no score is invented.

</details>

## 🧰 Tech stack

| Layer | Technology |
|---|---|
| Frontend | HTML, CSS, JavaScript, Bootstrap 5, Bootstrap Icons, Leaflet |
| Backend | PHP 8.2+ (Apache / XAMPP) |
| Database | MySQL / MariaDB |
| AI service | Python, FastAPI, PyTorch, Ultralytics YOLOv8, DINOv2, OpenCV |
| Notifications | python-telegram-bot |

## 🚀 Quick start

**Requirements (Windows):** [XAMPP](https://www.apachefriends.org/) with PHP 8.2+, [Python 3.11 or 3.12](https://www.python.org/downloads/) (tick *Add to PATH*), and internet for the first install. An NVIDIA GPU is optional.

```bat
git clone https://github.com/Silent0sky/FindTrackAI.git C:\FindTrackAI
cd C:\FindTrackAI

:: one-time setup, with fictional demo data
scripts\install.bat --with-demo

:: start Apache, MySQL, AI service and Telegram bot
scripts\start.bat

:: verify the installation
scripts\health_check.bat
```

Then open **http://localhost**.

### 🔑 Demo accounts

| Role | Username | Password |
|---|---|---|
| Administrator | `admin` | `Admin@12345` |
| Investigation Officer | `officer1` | `Officer@12345` |
| Family Member | `family1` | `Family@12345` |

> [!WARNING]
> These public passwords are for the local demo only. Change them before any other use, especially before sharing the site through a tunnel.

<details>
<summary><b>Telegram setup</b></summary>

1. Create a bot with **@BotFather** and copy the token.
2. In the portal open **Admin → Telegram**, paste the token and the public channel ID, then send a test message.
3. Add the bot to the channel as an administrator with *Post messages* permission.
4. Family members open **Family → Link Telegram**, get a 10-minute code and send `/link CODE` to the bot.

</details>

<details>
<summary><b>Upgrade an old database, or allow remote access</b></summary>

- `scripts\db_setup.py` detects the old schema and applies `database\migration_v2.sql`. Take a backup first.
- `scripts\cloudflare_quick_tunnel.bat` gives a temporary public URL. Put it in `APP_URL` in `config\.env`.

</details>

## 📂 Project structure

```text
FindTrack-AI/
├── website/        PHP portal (admin, family, investigation, public)
├── python-ai/      FastAPI service, detection and matching
├── telegram-bot/   Alerts and family notifications
├── database/       Schema, demo data, migration
├── scripts/        Install, start, stop, health check
├── storage/        Private media and logs (outside web root)
├── tests/          PHP and Python test suites
├── documentation/  Guides and reports
└── docs/           Project page for GitHub Pages
```

## 🧪 Testing

```bat
C:\xampp\php\php.exe tests\run_all.php
```

Last recorded run: **243 passed, 0 failed, 10 blocked**. The blocked checks need items such as the running AI service or a real Telegram token. See the [test report](documentation/TEST_REPORT.md).

## 🔒 Security and privacy

- Prepared statements, output escaping and CSRF tokens on forms
- Bcrypt password hashing and login throttling (5 attempts per 15 minutes)
- Role-based and case-level access control
- Upload type and size checks; media stored outside the web root
- Secrets kept in `config\.env`, which Git ignores
- Public pages show only officer-approved fields

Details: [SECURITY.md](SECURITY.md) · [Security notes](documentation/SECURITY.md)

## ⚠️ Limitations

- Visual similarity is affected by lighting, angle, pose and image quality.
- This is a local deployment, so the computer must stay on.
- Without an NVIDIA GPU, AI processing runs on the CPU and is slower.
- Camera capture and Telegram need a real device and token.

## 📚 Documentation

| Guide | Guide |
|---|---|
| [Installation](documentation/INSTALLATION.md) | [API reference](documentation/API_REFERENCE.md) |
| [Demo walkthrough](documentation/DEMO_WALKTHROUGH.md) | [Troubleshooting](documentation/TROUBLESHOOTING.md) |
| [Hardware compatibility](documentation/HARDWARE_COMPATIBILITY.md) | [Test report](documentation/TEST_REPORT.md) |
| [Project audit](documentation/PROJECT_AUDIT.md) | [GitHub publishing](documentation/GITHUB_SETUP.md) |

## 🤝 Contributing

Contributions within the academic scope are welcome. Run the tests and read [CONTRIBUTING.md](CONTRIBUTING.md) before opening a pull request.

## 📄 License

The project's own code is under the [MIT License](LICENSE). Third-party components keep their own licenses: Ultralytics YOLOv8 (**AGPL-3.0**), DINOv2 (Apache-2.0), PyTorch (BSD-style), OpenCV (Apache-2.0), FastAPI (MIT), Bootstrap and Bootstrap Icons (MIT), Leaflet (BSD-2-Clause), python-telegram-bot (LGPL-3.0). Check the AGPL terms before distributing or hosting a modified version.

## 🎓 Academic disclaimer

FindTrack AI is a BCA final-year prototype. It is not an official law-enforcement or biometric identification system. All bundled data is fictional. Any real use needs consent management, legal review and coordination with the proper authorities.

<div align="center">

---

⭐ **If you find this project useful, give it a star.**

</div>
