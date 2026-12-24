r"""
FindTrack AI - generate synthetic placeholder media for demo/testing.

These images are simple generated graphics WITHOUT any person, so they are
safe to upload when demonstrating upload validation and honest AI behaviour
(the pipeline will report 0 persons detected rather than pretending).
For the full demo workflow use YOUR OWN photo (selfie) or a licensed
free stock image of a person - never real missing-person photographs.

Usage: python scripts\generate_demo_media.py
Output: storage\temporary\demo_media\demo_photo_1.jpg ... + tiny mp4-style
        sample frame sequence is intentionally not produced (no fake persons).
"""
import sys
from pathlib import Path

try:
    import numpy as np
    import cv2
except ImportError:
    print("ERROR: install the project venv first (install.bat), then re-run.")
    sys.exit(1)

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "storage" / "temporary" / "demo_media"


def make_placeholder(path: Path, label: str, seed: int) -> None:
    rng = np.random.default_rng(seed)
    img = rng.integers(120, 220, (480, 640, 3), dtype=np.uint8)
    cv2.putText(img, "FINDTRACK AI DEMO", (70, 200), cv2.FONT_HERSHEY_SIMPLEX, 1.4, (20, 20, 20), 3)
    cv2.putText(img, label, (90, 280), cv2.FONT_HERSHEY_SIMPLEX, 0.9, (20, 20, 20), 2)
    cv2.putText(img, "no real persons in this image", (80, 330), cv2.FONT_HERSHEY_SIMPLEX, 0.7, (60, 60, 60), 2)
    cv2.imwrite(str(path), img, [cv2.IMWRITE_JPEG_QUALITY, 90])


def main() -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    for i in range(1, 4):
        path = OUT / f"demo_photo_{i}.jpg"
        make_placeholder(path, f"placeholder upload test {i}/3", seed=i)
        print(f"created {path.name}")
    print("\nThese images contain NO people: uploading them proves the pipeline runs")
    print("and reports honestly (0 persons detected). For a real end-to-end demo with")
    print("candidate matches, upload a personal/licensed photo of a person as the case")
    print("reference and a second similar photo as the sighting (see DEMO_WALKTHROUGH).")
    return 0


if __name__ == "__main__":
    sys.exit(main())
