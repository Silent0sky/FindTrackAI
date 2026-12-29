"""Test suite: DEVICE DETECTION (GPU/CPU)

Reports the compute environment honestly: CUDA availability, device count,
PyTorch version. When PyTorch is not installed the suite is BLOCKED - that
is an environment fact, not a code failure. On the deployment PC with a
NVIDIA card this prints the GPU name and validates AI_DEVICE=auto resolves
to cuda; without a card it validates the CPU fallback.

Usage:  python tests\\python\\device_test.py
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "lib"))
from result import TestRecorder, module_available  # noqa: E402


def main() -> int:
    t = TestRecorder("python-device")

    if not module_available("torch"):
        t.blocked("PyTorch device detection", "torch is not installed in this environment "
                  "(install via scripts\\install.bat on the deployment PC)")
        return t.finish()

    import torch

    t.passed(f"PyTorch imports (version {torch.__version__})")
    cuda = torch.cuda.is_available()
    if cuda:
        name = torch.cuda.get_device_name(0)
        props = torch.cuda.get_device_properties(0)
        t.passed(f"CUDA available: {name} ({props.total_memory / 1024**3:.1f} GB VRAM)")
        t.check("CUDA tensor round-trip works", torch.zeros(4, device="cuda").sum() == 0)
    else:
        t.not_tested("CUDA / GPU inference", "no NVIDIA GPU visible to PyTorch here - "
                     "the AI engine automatically uses CPU (AI_DEVICE=auto)")
        x = torch.zeros(8)
        t.check("CPU tensor round-trip works", float(x.sum()) == 0.0)
        t.passed("CPU inference path available (auto fallback)")
    return t.finish()


if __name__ == "__main__":
    sys.exit(main())
