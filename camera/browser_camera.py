"""Android Browser camera (phone streams frames over HTTP to Flask).

The phone never appears as a capture device here; frames arrive from the
authenticated mobile page via modules.multi_camera (device session token).
This module holds helpers for the server side of that handshake.
"""
import numpy as np


def decode_jpeg_bytes(jpeg_bytes):
    """Decode an incoming JPEG frame to BGR ndarray, or None."""
    try:
        import cv2
        arr = np.frombuffer(jpeg_bytes, dtype=np.uint8)
        frame = cv2.imdecode(arr, cv2.IMREAD_COLOR)
        if frame is None or frame.size == 0 or frame.shape[0] < 60:
            return None
        return frame
    except Exception:
        return None
