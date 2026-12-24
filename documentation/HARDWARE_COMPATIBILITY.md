# FindTrack AI - Hardware Compatibility Report & GPU Decision Matrix

> **How to produce YOUR real report:** run
> `python C:\FindTrackAI\scripts\detect_system.py`
> on your Dell Precision laptop. It prints a readable report and saves
> `scripts\hardware_report.txt` + `hardware_report.json`. `install.bat` runs
> this automatically as its first step and **never installs GPU dependencies
> until the actual GPU model, driver and CUDA compatibility are confirmed.**

---

## 1. Your stated hardware (from the project brief)

| Item | Stated | Notes |
|------|--------|-------|
| OS | Windows 10/11 | `detect_system.py` prints the exact edition + 22H2-style display version |
| RAM | 32 GB | more than enough for YOLOv8n + DINOv2 ViT-S/14 + MariaDB + Apache |
| GPU | "possibly Quadro P4000" | the script reads `nvidia-smi`; **never assumed** |
| Laptop | "possibly Precision 5430" | script queries WMI/PowerShell for the real model |
| Internet | available | needed for pip + first-run model downloads only |

## 2. GPU decision matrix (branch the installer actually takes)

### Branch A - Quadro P4000 confirmed (most likely for a Precision 5430)
- GPU: Quadro P4000 (Pascal, compute capability 6.1, 8 GB VRAM).
- CUDA support: Pascal (sm_6.1) is supported by CUDA 12.1 wheels used by PyTorch.
- Driver requirement for the cu121 wheel: **NVIDIA driver >= 531.14 on Windows**. The Precision 5430 P4000 driver is usually much newer; `detect_system.py` prints your exact driver.
- Recommended configuration:
  - `pip install torch torchvision --index-url https://download.pytorch.org/whl/cu121`
  - YOLO: `yolov8n.pt` (lightweight, ~3.2 M params) - runs comfortably in well under 2 GB VRAM
  - DINOv2: `dinov2_vits14` (~22 M params) - runs fine on 8 GB VRAM
  - `MAX_WORKERS=1` (default) - keeps GPU memory stable
- Expected performance on a P4000: person detection ~30-80 ms/frame; a 60-second sighting video sampled every 2 s processes in roughly 15-40 s.

### Branch B - different/newer NVIDIA GPU detected
- The installer picks the CUDA 12.1 (or 11.8 for older drivers) wheel based on the driver version reported by `nvidia-smi`.
- 8 GB VRAM or more: identical settings to Branch A.
- 4-6 GB VRAM: keep `MAX_WORKERS=1`; YOLOv8n still fits easily.

### Branch C - NVIDIA GPU present but old driver
- Driver < 511.23: cu121/cu118 wheels will not initialise.
- The installer **verifies `torch.cuda.is_available()` at runtime** and, when it is False, prints a clear warning and continues with the CPU wheel (functional but slower). Update the driver from https://www.nvidia.com/drivers and re-run `install.bat` to switch to GPU.

### Branch D - no NVIDIA GPU / nvidia-smi missing
- Installer uses `pip install torch torchvision --index-url https://download.pytorch.org/whl/cpu`.
- Everything works on CPU; a 60 s video takes roughly 1-4 minutes depending on sampling.
- `AI_DEVICE=cpu` can also be forced in `config\.env` at any time.

### Branch E - GPU fails during inference at runtime
- `detection.py` catches GPU inference exceptions, moves the model to CPU and retries the same frame automatically; the job records `device_used=cpu` in the analysis row. No fabricated results are ever produced.

## 3. Resource limits built into the pipeline (protect the 8 GB VRAM)

| Limit | Default (.env) | Purpose |
|-------|----------------|---------|
| MAX_IMAGE_MB | 15 | upload guard |
| MAX_VIDEO_MB | 200 | upload guard |
| MAX_VIDEO_SECONDS | 120 | rejects over-long videos BEFORE decoding |
| FRAME_INTERVAL_SECONDS | 2 | frame sampling rate |
| MAX_FRAMES | 150 | hard cap per job |
| MAX_WORKERS | 1 | one GPU job at a time |
| YOLO_IMGSZ | 640 | inference resolution |
| torch.cuda.empty_cache() | automatic | called after every frame |

## 4. Disk requirements

- XAMPP ~ 1-2 GB, Python venv with CUDA torch ~ 3-5 GB, models ~ 300 MB (yolov8n 6 MB + DINOv2 ViT-S ~ 90 MB + torch-hub cache), storage grows with media.
- **Plan ~ 12 GB free on C:.** `detect_system.py` prints your free space.

## 5. Python version

- Preferred: **3.11** (also tested logic-compatible with 3.10/3.12).
- `install.bat` prefers `py -3.11`, then `py -3.12`, then `python` in PATH.
- PyTorch wheels used: torch >= 2.x from the official selector https://pytorch.org/get-started/locally/ (the installer automates exactly that choice).

## 6. CPU fallback summary

Every component degrades gracefully without a GPU:

| Component | GPU mode | CPU mode |
|-----------|----------|----------|
| YOLO person detection | cuda:0 | cpu (works) |
| DINOv2 features | cuda | cpu (works; slower) |
| FAISS / matching | NumPy cosine (same code) | NumPy cosine |
| Telegram bot | unchanged | unchanged |
| Web portal | unchanged | unchanged |

If the DINOv2 torch-hub download is unavailable (offline lab), `DINO_ENABLE=auto` automatically falls back to OpenCV HOG features - matching still runs, clearly labelled `hog_fallback` in every result. Vectors produced by different methods are never compared.
