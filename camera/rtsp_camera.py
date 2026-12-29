"""RTSP / IP / ONVIF camera source helpers (FFMPEG-backed via OpenCV)."""
import urllib.parse

import cv2


def build_rtsp_url(cfg):
    """Compose rtsp URL with credentials for rtsp/ip/onvif camera rows."""
    base = (cfg.get("rtsp_url") or "").strip()
    ip = (cfg.get("ip_address") or "").strip()
    path = (cfg.get("stream_path") or "").strip().lstrip("/")
    port = cfg.get("port")
    user = cfg.get("username") or ""
    pwd = cfg.get("password") or ""

    if base.startswith("rtsp://"):
        parts = urllib.parse.urlsplit(base)
        netloc = parts.netloc
        if user and "@" not in netloc:
            hostport = netloc
            cred = urllib.parse.quote(user, safe="")
            if pwd:
                cred += ":" + urllib.parse.quote(pwd, safe="")
            netloc = cred + "@" + hostport
        url = urllib.parse.urlunsplit(("rtsp", netloc, parts.path, parts.query, ""))
        if path and not parts.path.strip("/"):
            url = url.rstrip("/") + "/" + path
        return url

    if ip:
        host = ip
        if "://" in host:
            scheme, _, rest = host.partition("://")
            host = rest.split("/")[0]
        netloc = host if not port else f"{host}:{int(port)}"
        if user:
            cred = urllib.parse.quote(user, safe="")
            if pwd:
                cred += ":" + urllib.parse.quote(pwd, safe="")
            netloc = cred + "@" + netloc
        return f"rtsp://{netloc}/{path or 'stream'}"

    return ""


def open_capture(cfg, connect_timeout=8):
    """Open an RTSP/IP stream. Returns (cap, url) or (None, url)."""
    url = build_rtsp_url(cfg)
    if not url:
        return None, ""
    try:
        cap = cv2.VideoCapture(url, cv2.CAP_FFMPEG)
        cap.set(cv2.CAP_PROP_BUFFERSIZE, 1)
        if not cap.isOpened():
            cap.release()
            return None, url
        return cap, url
    except Exception:
        return None, url
