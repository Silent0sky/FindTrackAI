"""USB webcam source helpers."""
import cv2


def open_capture(device_index):
    """Open a USB webcam by index. Returns cv2.VideoCapture or None."""
    api = cv2.CAP_DSHOW if hasattr(cv2, "CAP_DSHOW") else 0
    try:
        import os
        if os.name != "nt":
            api = cv2.CAP_ANY
        cap = cv2.VideoCapture(int(device_index), api)
        if not cap.isOpened():
            cap.release()
            cap = cv2.VideoCapture(int(device_index))       # fallback default API
        if not cap.isOpened():
            cap.release()
            return None
        cap.set(cv2.CAP_PROP_FRAME_WIDTH, 960)
        cap.set(cv2.CAP_PROP_FRAME_HEIGHT, 540)
        cap.set(cv2.CAP_PROP_BUFFERSIZE, 1)
        return cap
    except Exception:
        return None


def list_webcams(max_probe=4):
    """Probe indexes 0..max_probe-1 for available webcams (Windows-friendly)."""
    found = []
    for idx in range(max_probe):
        cap = open_capture(idx)
        if cap is not None:
            ok, frame = cap.read()
            cap.release()
            if ok and frame is not None:
                found.append({"index": idx, "size": [frame.shape[1], frame.shape[0]]})
    return found
