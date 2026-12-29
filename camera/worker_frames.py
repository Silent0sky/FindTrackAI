"""Shared worker frame helpers: offline placeholder generation."""
import io


def placeholder_jpeg(text="OFFLINE / NOT STARTED"):
    """Plain grey JPEG placeholder - clearly marked, never fakes live video."""
    import numpy as np
    try:
        import cv2
    except ImportError:                      # pragma: no cover
        return b""
    img = np.full((270, 480, 3), 38, dtype=np.uint8)
    img[:, :] = (48, 42, 34)                 # dark navy-ish BGR
    cv2.putText(img, "FINDTRACK AI", (130, 110), cv2.FONT_HERSHEY_SIMPLEX,
                0.9, (222, 179, 92), 2, cv2.LINE_AA)
    cv2.putText(img, text, (120, 160), cv2.FONT_HERSHEY_SIMPLEX,
                0.6, (200, 200, 200), 1, cv2.LINE_AA)
    ok, buf = cv2.imencode(".jpg", img, [int(cv2.IMWRITE_JPEG_QUALITY), 70])
    return buf.tobytes() if ok else b""
