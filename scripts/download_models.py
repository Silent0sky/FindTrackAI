#!/usr/bin/env python3
"""Download AI model weights for FindTrack AI.

YOLOv8n   -> models/yolov8n.pt                    (~6.5 MB)
DINOv2    -> models/dinov2_vits14_pretrain.pth    (~88 MB)

Run INSIDE the activated virtual environment:
    python scripts/download_models.py

Requires internet ONCE. After the download the app runs fully offline.
"""
import os
import sys
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MODELS = os.path.join(ROOT, "models")
os.makedirs(MODELS, exist_ok=True)

YOLO_URL = "https://github.com/ultralytics/assets/releases/download/v8.3.0/yolov8n.pt"
YOLO_OUT = os.path.join(MODELS, "yolov8n.pt")

DINO_OUT = os.path.join(MODELS, "dinov2_vits14_pretrain.pth")


def download(url, out):
    if os.path.exists(out):
        print(f"[skip] {out} already exists")
        return True
    print(f"[get ] {url}")
    try:
        urllib.request.urlretrieve(url, out)
        print(f"[ok  ] saved {out} ({os.path.getsize(out) // 1024} KB)")
        return True
    except Exception as exc:
        print(f"[fail] {exc}")
        return False


def main():
    ok = download(YOLO_URL, YOLO_OUT)

    if os.path.exists(DINO_OUT):
        print(f"[skip] {DINO_OUT} already exists")
        ok = ok and True
    else:
        print("[get ] DINOv2 via torch.hub (downloads repo code + weights)...")
        try:
            import torch
            model = torch.hub.load("facebookresearch/dinov2", "dinov2_vits14", pretrained=True)
            torch.save(model.state_dict(), DINO_OUT)
            print(f"[ok  ] saved {DINO_OUT} ({os.path.getsize(DINO_OUT) // 1024 // 1024} MB)")
        except Exception as exc:
            print(f"[fail] DINOv2 download failed: {exc}")
            print("       Matching stays DISABLED until this succeeds.")
            ok = False
    print("\nDone." if ok else "\nIncomplete - see the messages above.")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
