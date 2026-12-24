"""
FindTrack AI - decide which PyTorch build to install based on the hardware
report produced by detect_system.py. Prints machine-readable lines that
install.bat consumes:

    TORCH_INDEX=<pip index url>
    TORCH_LABEL=<human label>
"""
import json
import re
import subprocess
import shutil
import sys
from pathlib import Path

CU121_MIN_DRIVER = (531, 14)  # NVIDIA driver >= 531.14 (Windows) for CUDA 12.1 wheels
CU118_MIN_DRIVER = (511, 23)  # conservative CUDA 11.8 support threshold


def gpu_from_nvidia_smi():
    exe = shutil.which("nvidia-smi")
    if not exe:
        return None
    try:
        out = subprocess.run(
            [exe, "--query-gpu=name,driver_version", "--format=csv,noheader"],
            capture_output=True, text=True, timeout=15,
            creationflags=0x08000000 if sys.platform == "win32" else 0,
        ).stdout.strip()
        if out:
            parts = [p.strip() for p in out.splitlines()[0].split(",")]
            return {"name": parts[0], "driver": parts[1] if len(parts) > 1 else ""}
    except (OSError, subprocess.TimeoutExpired):
        pass
    return None


def driver_tuple(driver: str):
    m = re.match(r"(\d+)\.(\d+)", driver or "")
    if not m:
        return (0, 0)
    return (int(m.group(1)), int(m.group(2)))


def main() -> int:
    gpu = gpu_from_nvidia_smi()
    if gpu is None:
        print("TORCH_INDEX=https://download.pytorch.org/whl/cpu")
        print("TORCH_LABEL=CPU")
        return 0

    drv = driver_tuple(gpu["driver"])
    print(f"# GPU: {gpu['name']} driver {gpu['driver']}")
    if drv >= CU121_MIN_DRIVER:
        print("TORCH_INDEX=https://download.pytorch.org/whl/cu121")
        print("TORCH_LABEL=CUDA 12.1")
    elif drv >= CU118_MIN_DRIVER:
        print("TORCH_INDEX=https://download.pytorch.org/whl/cu118")
        print("TORCH_LABEL=CUDA 11.8")
    else:
        # old driver: try CUDA first anyway is risky; choose CPU and tell user to update
        print("TORCH_INDEX=https://download.pytorch.org/whl/cpu")
        print("TORCH_LABEL=CPU (driver too old for CUDA wheels - update NVIDIA driver)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
