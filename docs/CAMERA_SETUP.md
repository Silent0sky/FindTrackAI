# Camera Setup Guide

All camera types appear in one unified dashboard: **Camera Management**
(`/cameras/`), and live video appears in **Live Monitoring** (`/monitoring/`).

> ⚠️ Only connect cameras you are **authorized** to monitor. Never expose RTSP
> camera ports to the public internet.

---

## 1. USB Webcam (PC)

1. Plug the webcam into the PC running FindTrack AI.
2. Camera Management → **Detect webcams** (lists available indexes and sizes).
3. Add Camera → type **USB Webcam** → choose the device index → Save.
4. Click **Start** on the camera card (or open Live Monitoring → Start).

Notes:
- Close other apps using the camera (Zoom/Teams hold the device).
- Windows uses DirectShow; Linux uses V4L2. The app probes both paths.

## 2. Android Browser Camera (phone as wireless camera)

The phone streams frames over HTTP to the server — multiple phones supported,
each with its own authenticated device session.

**One-time server preparation**

- Browser camera access requires a **secure context** (HTTPS or localhost).
  On the PC itself `http://127.0.0.1:5000` works. For a phone on the LAN, use
  the local HTTPS setup in README §7 (a self-signed certificate is fine for
  development; accept the browser warning on the phone).

**Steps**

1. Add Camera → type **Android Browser** → name + location (e.g. "Main Entrance") → Save.
2. Camera Management → *Android phone cameras* box → **Manage device tokens** →
   create a session for that camera (optionally label it "Phone 1").
3. On the phone, open `http://SERVER_IP:5000/monitoring/mobile` (or the HTTPS address),
   enter the device token, allow the camera permission, pick front/rear, tap **Start Camera**.
4. The camera appears in Live Monitoring with **LIVE** status, FPS and last-frame time.
5. Start / pause / stop from the phone page; revoke sessions any time from the
   device sessions page.

Connection rules: phone and server must be on the same reachable network;
Wi-Fi **client isolation must be off**; no login is needed on the phone — the
device token IS the authentication and it expires (default 24 h).

## 3. Android RTSP Camera (phone as RTSP source)

⚠️ The normal Android camera app does **NOT** provide RTSP. Install a
compatible RTSP streaming app (search the Play Store for "IP Webcam" style
apps), start its server, note the URL it shows (e.g.
`rtsp://192.168.1.7:8080/h264_ulaw.sdp`).

1. Add Camera → type **Android RTSP** → paste the RTSP URL (or IP + port + path)
   → credentials if the app sets them → **Test connection** → Save → Start.
2. Keep the streaming app in the foreground (Android may pause it in background).

## 4. Network IP Camera / ONVIF

**Manual (always works)**

1. Add Camera → type **IP Camera** (or ONVIF Camera).
2. Enter IP, port (default 554), stream path and credentials:
   - Hikvision: `Streaming/Channels/101`
   - Dahua: `cam/realmonitor?channel=1&subtype=0`
   - Generic: `stream`
   (or paste the full `rtsp://...` URL).
3. **Test connection** → Save → Start.

**ONVIF discovery**

- Camera Management → the ONVIF discover endpoint probes the LAN via
  WS-Discovery multicast and can also fetch the RTSP URI from ONVIF devices
  (GetStreamUri with digest auth).
- Discovery **cannot cross VLANs** and fails on networks that block multicast —
  manual add always works in that case.

## Troubleshooting

| Symptom | Likely cause / fix |
|---|---|
| `Test` OK but Start shows offline | Firewall blocking the RTSP port; camera in use by another app |
| Stream opens, no frame | Wrong stream path or codec; try the full URL from the vendor tool |
| Phone page says camera blocked | Use HTTPS (or localhost); allow the permission |
| Camera unreachable from server | Wi-Fi client isolation ON; different subnet; VPN isolating devices |
| `Concurrent camera limit reached` | Raise `FINDTRACK_MAX_CAMERAS` or stop another camera |
| Camera fails repeatedly | Other cameras keep working — each camera has an isolated worker; check the error text on the card and the camera events panel |

Each camera runs in its **own worker thread** with automatic reconnection
(exponential backoff, capped at 15 s). A failed camera never stops the others.
