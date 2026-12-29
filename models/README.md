# AI Model Weights

FindTrack AI needs **two free, open weights files** in this folder.
They are downloaded separately (not included in the repository/ZIP) —
run once with internet, afterwards the app works fully offline:

```
python scripts/download_models.py
```

Super admins can also download a missing weight file from the Dashboard's
AI model controls. The app saves it to the existing configured model path.
This only downloads weights; it does not install or repair Python packages
or Torch DLLs.

On Windows, if PyTorch reports `DLL load failed while importing _C`, install
the Microsoft [Visual C++ Redistributable x64](https://aka.ms/vs/17/release/vc_redist.x64.exe)
and restart FindTrack AI. The web application can start while this optional AI
runtime is unavailable, but detection and matching will remain disabled.

| File                          | Model            | Size    | Used for                        | Required for |
|-------------------------------|------------------|---------|---------------------------------|--------------|
| `yolov8n.pt`                  | YOLOv8-nano      | ~6.5 MB | Person detection (bounding boxes + confidence) | Live detection |
| `dinov2_vits14_pretrain.pth`  | DINOv2 ViT-S/14  | ~88 MB  | Visual feature embeddings       | Matching (candidates) |

## Manual download

If the script fails, download manually:

1. **YOLOv8n** — from the official Ultralytics release:
   `https://github.com/ultralytics/assets/releases/download/v8.3.0/yolov8n.pt`
   Save as `models/yolov8n.pt`.

2. **DINOv2 ViT-S/14** — from the official Facebook Research DINOv2 release:
   `https://dl.fbaipublicfiles.com/dinov2/dinov2_vits14/dinov2_vits14_pretrain.pth`
   Save as `models/dinov2_vits14_pretrain.pth`.

(First run also caches the small DINOv2 model *code* from GitHub into
`~/.cache/torch/hub` — this needs internet once. To pre-download it:
`python -c "import torch; torch.hub.load('facebookresearch/dinov2', 'dinov2_vits14', pretrained=False)"`.)

## Behaviour without weights

The app **never fakes AI results**:

- Without `yolov8n.pt` → no person detection; the dashboard shows
  `YOLO: failed` with the reason.
- Without DINOv2 → matching is explicitly **DISABLED**; frames are still
  detected (if YOLO is present) but no candidates are produced and the UI
  states `DINOv2: failed`.

## GPU acceleration

- The device is printed on the dashboard (`device: cpu` or `device: cuda`).
- On NVIDIA GPUs with a CUDA-enabled PyTorch build, inference runs on CUDA
  automatically (`FINDTRACK_AI_DEVICE=auto`). On CPU-only machines the same
  pipeline runs on CPU (slower, suitable for a few cameras at ~1 frame/1.5 s).
- CUDA is **checked, never assumed**: if `torch.cuda.is_available()` is false
  the app falls back to CPU and says so.

## Re-computing embeddings

After (re)installing DINOv2, open any approved case and press
**Re-embed** to (re)compute reference embeddings for that case.
