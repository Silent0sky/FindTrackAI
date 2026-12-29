"""Network IP camera source - thin wrapper over the RTSP loader with
IP-camera specific URL conventions (e.g. /live/ch0 for many brands)."""

BRAND_PATHS = {
    "hikvision": "Streaming/Channels/101",
    "dahua": "cam/realmonitor?channel=1&subtype=0",
    "generic": "stream",
    "axis": "mjpg/video.mjpg",
    "tp-link": "stream1",
}


def default_stream_path(brand):
    return BRAND_PATHS.get((brand or "generic").lower(), BRAND_PATHS["generic"])


def open_capture(cfg, connect_timeout=8):
    from camera.rtsp_camera import build_rtsp_url
    import cv2
    url = build_rtsp_url(cfg)
    if not url:
        return None, ""
    cap = cv2.VideoCapture(url, cv2.CAP_FFMPEG)
    cap.set(cv2.CAP_PROP_BUFFERSIZE, 1)
    if not cap.isOpened():
        cap.release()
        return None, url
    return cap, url
