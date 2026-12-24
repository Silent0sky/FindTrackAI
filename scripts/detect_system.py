r"""
FindTrack AI - hardware detection (STEP 1 of every installation).

Detects and reports:
  - Windows version (also works on Linux/macOS for development)
  - CPU model + cores
  - installed RAM
  - free disk space on the project drive
  - NVIDIA GPU name, VRAM, driver version (nvidia-smi)
  - CUDA availability + PyTorch status (only if torch is importable)
  - Python version

Pure standard library: it MUST run before the virtual environment exists.
Writes a copy of the report to scripts\hardware_report.txt (and .json).

Run:  python C:\FindTrackAI\scripts\detect_system.py
      python C:\FindTrackAI\scripts\detect_system.py --json   (machine readable)
"""
import ctypes
import json
import platform
import re
import shutil
import subprocess
import sys
from datetime import datetime
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]


def run_command(cmd: list, timeout: int = 15):
    """Run a command, return stdout or None. Never raises."""
    try:
        exe = shutil.which(cmd[0])
        if not exe:
            return None
        result = subprocess.run([exe] + cmd[1:], capture_output=True, text=True,
                                timeout=timeout, creationflags=0 if sys.platform != "win32" else 0x08000000)
        return result.stdout.strip() if result.returncode == 0 else None
    except (OSError, subprocess.TimeoutExpired):
        return None


def detect_os() -> dict:
    info = {
        "system": platform.system(),
        "python_version": sys.version.split()[0],
        "python_executable": sys.executable,
        "python_bitness": platform.architecture()[0],
    }
    if sys.platform == "win32":
        win = platform.win32_ver()
        info["windows_version"] = f"{win[0]} {win[1]} (build {platform.version()})"
        try:
            import winreg

            key = winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE,
                                 r"SOFTWARE\Microsoft\Windows NT\CurrentVersion")
            display = winreg.QueryValueEx(key, "DisplayVersion")[0]
            info["windows_display_version"] = display  # e.g. 22H2
        except OSError:
            pass
        machine = run_command(["powershell", "-NoProfile", "-Command",
                               "(Get-CimInstance Win32_ComputerSystem).Manufacturer + ' ' + (Get-CimInstance Win32_ComputerSystem).Model"])
        info["machine_model"] = machine or "unknown"
    else:
        info["windows_version"] = "n/a (non-Windows host)"
        info["machine_model"] = "n/a"
    return info


def detect_cpu() -> dict:
    info = {"model": platform.processor() or "unknown", "cores": "?", "logical": "?"}
    if sys.platform == "win32":
        out = run_command(["wmic", "cpu", "get", "name,numberofcores,numberoflogicalprocessors", "/format:list"])
        if out:
            data = dict(
                line.split("=", 1) for line in out.splitlines() if "=" in line
            )
            info["model"] = data.get("Name", info["model"]).strip()
            info["cores"] = data.get("NumberOfCores", "?").strip()
            info["logical"] = data.get("NumberOfLogicalProcessors", "?").strip()
        else:  # modern Windows removed wmic; use PowerShell
            out = run_command(["powershell", "-NoProfile", "-Command",
                               "Get-CimInstance Win32_Processor | Select-Object -First 1 | "
                               "ForEach-Object { $_.Name + ';' + $_.NumberOfCores + ';' + $_.NumberOfLogicalProcessors }"])
            if out and ";" in out:
                name, cores, logical = out.split(";", 2)
                info.update(model=name.strip(), cores=cores.strip(), logical=logical.strip())
    else:
        import os as _os
        import multiprocessing as _mp
        try:
            info["logical"] = str(len(_os.sched_getaffinity(0)))
        except (AttributeError, OSError):
            info["logical"] = str(_mp.cpu_count())
        info["cores"] = info["logical"]
    return info


def detect_ram() -> dict:
    total_bytes = 0
    if sys.platform == "win32":
        try:
            class MEMORYSTATUSEX(ctypes.Structure):
                _fields_ = [
                    ("dwLength", ctypes.c_ulong), ("dwMemoryLoad", ctypes.c_ulong),
                    ("ullTotalPhys", ctypes.c_ulonglong), ("ullAvailPhys", ctypes.c_ulonglong),
                    ("ullTotalPageFile", ctypes.c_ulonglong), ("ullAvailPageFile", ctypes.c_ulonglong),
                    ("ullTotalVirtual", ctypes.c_ulonglong), ("ullAvailVirtual", ctypes.c_ulonglong),
                    ("ullAvailExtendedVirtual", ctypes.c_ulonglong),
                ]

            stat = MEMORYSTATUSEX()
            stat.dwLength = ctypes.sizeof(MEMORYSTATUSEX)
            ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(stat))
            total_bytes = stat.ullTotalPhys
        except OSError:
            pass
    else:
        try:
            with open("/proc/meminfo") as fh:
                for line in fh:
                    if line.startswith("MemTotal"):
                        total_bytes = int(line.split()[1]) * 1024
                        break
        except OSError:
            pass
    return {"total_gb": round(total_bytes / 1024**3, 1) if total_bytes else None}


def detect_disks() -> list:
    out = []
    roots = [PROJECT_ROOT, Path("C:\\") if sys.platform == "win32" else Path("/")]
    seen = set()
    for root in roots:
        try:
            total, used, free = shutil.disk_usage(root)
            if root.resolve() in seen:
                continue
            seen.add(root.resolve())
            out.append({
                "path": str(root),
                "total_gb": round(total / 1024**3, 1),
                "free_gb": round(free / 1024**3, 1),
            })
        except OSError:
            continue
    return out


def detect_gpu() -> dict:
    """Parse nvidia-smi for GPU name, VRAM and driver; decide CUDA wheel guidance."""
    info = {"present": False, "name": None, "vram_mb": None, "driver_version": None,
            "cuda_reported": None, "sm_version": None}
    out = run_command([
        "nvidia-smi",
        "--query-gpu=name,memory.total,driver_version,compute_cap",
        "--format=csv,noheader,nounits",
    ])
    if out:
        first = out.splitlines()[0]
        parts = [p.strip() for p in first.split(",")]
        if len(parts) >= 3:
            info["present"] = True
            info["name"] = parts[0]
            try:
                info["vram_mb"] = int(float(parts[1]))
            except ValueError:
                pass
            info["driver_version"] = parts[2]
        if len(parts) >= 4:
            info["sm_version"] = parts[3]
        detail = run_command(["nvidia-smi"])
        if detail:
            match = re.search(r"CUDA Version:\s*([\d.]+)", detail)
            if match:
                info["cuda_reported"] = match.group(1)
    return info


def detect_pytorch() -> dict:
    info = {"installed": False, "version": None, "cuda_available": None,
            "cuda_built": None, "device": None, "torchvision": None, "ultralytics": None}
    try:
        import torch  # noqa

        info["installed"] = True
        info["version"] = torch.__version__
        info["cuda_built"] = torch.version.cuda
        info["cuda_available"] = bool(torch.cuda.is_available())
        info["device"] = torch.cuda.get_device_name(0) if info["cuda_available"] else "cpu"
    except Exception as exc:
        info["error"] = str(exc)
        return info
    try:
        import torchvision  # noqa

        info["torchvision"] = torchvision.__version__
    except Exception:
        pass
    try:
        import ultralytics  # noqa

        info["ultralytics"] = ultralytics.__version__
    except Exception:
        pass
    return info


def recommendation(gpu: dict, torch_info: dict) -> list:
    """Hardware-driven install guidance (verified at runtime by install.bat)."""
    steps = []
    if not gpu["present"]:
        steps.append(
            "No NVIDIA GPU detected -> install CPU-only PyTorch: "
            "pip install torch torchvision --index-url https://download.pytorch.org/whl/cpu"
        )
        steps.append("CPU inference will be used automatically (slower but fully functional).")
        return steps

    steps.append(f"GPU detected: {gpu['name']} with {gpu['vram_mb']} MB VRAM "
                 f"(driver {gpu['driver_version']}, nvidia-smi CUDA runtime {gpu['cuda_reported'] or '?'}).")
    driver_parts = (gpu["driver_version"] or "").split(".")
    try:
        driver_major_minor = (int(driver_parts[0]), int(driver_parts[1] or 0))
    except (ValueError, IndexError):
        driver_major_minor = (0, 0)
    # cu121 wheels need >= 531.14 on Windows; older drivers should be updated
    if driver_major_minor >= (531, 14):
        steps.append(
            "Driver supports CUDA 12.x -> installer will use: "
            "pip install torch torchvision --index-url https://download.pytorch.org/whl/cu121"
        )
    elif driver_major_minor >= (511, 23):
        steps.append(
            "Driver supports CUDA 11.8 -> installer will use: "
            "pip install torch torchvision --index-url https://download.pytorch.org/whl/cu118 "
            "(or update the driver from nvidia.com/drivers for CUDA 12.x)"
        )
    else:
        steps.append(
            "Driver is too old for current CUDA wheels -> UPDATE the driver from "
            "https://www.nvidia.com/drivers, or the installer falls back to CPU wheels."
        )
    if torch_info.get("installed") and torch_info.get("cuda_available"):
        steps.append("PyTorch already installed and CUDA IS available - no reinstall needed.")
    elif torch_info.get("installed"):
        steps.append("PyTorch installed but torch.cuda.is_available() is False - install.bat "
                     "will verify and fall back to CPU automatically.")
    return steps


def main() -> int:
    is_json = "--json" in sys.argv
    os_info = detect_os()
    cpu = detect_cpu()
    ram = detect_ram()
    disks = detect_disks()
    gpu = detect_gpu()
    torch_info = detect_pytorch()
    recos = recommendation(gpu, torch_info)

    report = {
        "generated_at": datetime.now().isoformat(timespec="seconds"),
        "os": os_info,
        "cpu": cpu,
        "ram": ram,
        "disks": disks,
        "gpu": gpu,
        "pytorch": torch_info,
        "recommendations": recos,
    }

    scripts_dir = Path(__file__).resolve().parent
    try:
        (scripts_dir / "hardware_report.json").write_text(json.dumps(report, indent=2))
    except OSError:
        pass

    if is_json:
        print(json.dumps(report, indent=2))
        return 0

    lines = []
    lines.append("=" * 72)
    lines.append("FindTrack AI - HARDWARE COMPATIBILITY REPORT")
    lines.append(f"Generated: {report['generated_at']}")
    lines.append("=" * 72)
    lines.append("")
    lines.append(f"Operating system : {os_info['system']} {os_info.get('windows_version', '')}"
                 f"  [{os_info.get('windows_display_version', '')}]".replace("  []", ""))
    lines.append(f"Laptop / PC      : {os_info['machine_model']}")
    lines.append(f"Python           : {os_info['python_version']} ({os_info['python_bitness']})")
    lines.append(f"Python exe       : {os_info['python_executable']}")
    lines.append(f"CPU              : {cpu['model']}")
    lines.append(f"CPU cores        : {cpu['cores']} physical / {cpu['logical']} logical")
    lines.append(f"Installed RAM    : {ram['total_gb']} GB" if ram['total_gb'] else "Installed RAM    : unknown")
    for d in disks:
        lines.append(f"Disk ({d['path']})   : {d['free_gb']} GB free of {d['total_gb']} GB")
    lines.append("")
    lines.append("-" * 72)
    lines.append("GPU / CUDA")
    lines.append("-" * 72)
    if gpu["present"]:
        lines.append(f"NVIDIA GPU        : {gpu['name']}")
        lines.append(f"VRAM              : {gpu['vram_mb']} MB")
        lines.append(f"Driver version    : {gpu['driver_version']}")
        lines.append(f"nvidia-smi CUDA   : {gpu['cuda_reported'] or 'n/a'}")
        lines.append(f"Compute capability: {gpu['sm_version'] or 'n/a'}")
    else:
        lines.append("No NVIDIA GPU detected (or nvidia-smi not found).")
        lines.append("Mode: CPU inference fallback (functional, slower).")
    lines.append("")
    lines.append("-" * 72)
    lines.append("PyTorch / AI stack")
    lines.append("-" * 72)
    if torch_info.get("installed"):
        lines.append(f"PyTorch           : {torch_info['version']} (CUDA build {torch_info.get('cuda_built')})")
        lines.append(f"CUDA available    : {torch_info.get('cuda_available')}")
        lines.append(f"TorchVision       : {torch_info.get('torchvision') or 'not installed'}")
        lines.append(f"Ultralytics YOLO  : {torch_info.get('ultralytics') or 'not installed'}")
        lines.append(f"Active device     : {torch_info.get('device')}")
    else:
        err = torch_info.get("error", "")
        lines.append("PyTorch           : not installed yet")
        if "DLL" in err or "No module" in err:
            lines.append(f"(import error detail: {err[:120]})")
    lines.append("")
    lines.append("-" * 72)
    lines.append("RECOMMENDATION")
    lines.append("-" * 72)
    for step in recos:
        lines.append(" * " + step)
    lines.append("")
    lines.append("Next: run C:\\FindTrackAI\\scripts\\install.bat (it uses this report to pick")
    lines.append("the correct PyTorch build and verifies CUDA at runtime, falling back to CPU).")
    lines.append("=" * 72)
    text = "\n".join(lines)
    print(text)
    try:
        (scripts_dir / "hardware_report.txt").write_text(text, encoding="utf-8")
    except OSError:
        pass
    return 0


if __name__ == "__main__":
    sys.exit(main())
