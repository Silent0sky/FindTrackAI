"""First-run environment setup for the ``python app.py`` launcher."""

import hashlib
import os
from pathlib import Path
import subprocess
import sys
import venv

PROJECT_ROOT = Path(__file__).resolve().parent
ENV_DIR = PROJECT_ROOT / "venv"
REQUIREMENTS_FILE = PROJECT_ROOT / "requirements.txt"
INSTALL_MARKER = ENV_DIR / ".findtrack-requirements.sha256"
CPU_TORCH_INDEX = "https://download.pytorch.org/whl/cpu"

_IMPORT_PROBE = """
import importlib
import sys

for module in ("flask", "cv2", "numpy", "PIL", "requests", "cryptography"):
    try:
        importlib.import_module(module)
    except Exception as exc:
        print(f"CORE_IMPORT_ERROR:{module}:{type(exc).__name__}:{exc}", file=sys.stderr)
        raise SystemExit(1)

try:
    importlib.import_module("torch")
except Exception as exc:
    print(f"OPTIONAL_IMPORT_ERROR:torch:{type(exc).__name__}:{exc}", file=sys.stderr)
else:
    for module in ("torchvision", "ultralytics"):
        try:
            importlib.import_module(module)
        except Exception as exc:
            print(f"OPTIONAL_IMPORT_ERROR:{module}:{type(exc).__name__}:{exc}", file=sys.stderr)
"""


def _environment_python(environment: Path) -> Path:
    if os.name == "nt":
        return environment / "Scripts" / "python.exe"
    return environment / "bin" / "python"


def _requirements_hash(requirements_file: Path) -> str:
    return hashlib.sha256(requirements_file.read_bytes()).hexdigest()


def _probe_runtime(python: Path) -> tuple[bool, str]:
    result = subprocess.run(
        [str(python), "-c", _IMPORT_PROBE],
        cwd=str(PROJECT_ROOT),
        capture_output=True,
        text=True,
        check=False,
    )
    output = "\n".join(part for part in (result.stdout, result.stderr) if part).strip()
    return result.returncode == 0, output


def _torch_import_failed(output: str) -> bool:
    return any(
        f"OPTIONAL_IMPORT_ERROR:{module}:" in output
        for module in ("torch", "torchvision")
    )


def _optional_import_failed(output: str) -> bool:
    return "OPTIONAL_IMPORT_ERROR:" in output


def _run_pip(python: Path, arguments: list[str]) -> None:
    subprocess.run(
        [str(python), "-m", "pip", *arguments],
        cwd=str(PROJECT_ROOT),
        check=True,
    )


def _ensure_dependencies(
    python: Path,
    requirements_file: Path,
    marker: Path,
    new_environment: bool,
) -> None:
    fingerprint = _requirements_hash(requirements_file)
    marker_matches = marker.is_file() and marker.read_text(encoding="ascii").strip() == fingerprint
    runtime_ready, probe_output = _probe_runtime(python)
    if not new_environment and marker_matches and runtime_ready:
        print("[FindTrack AI] Web dependencies are ready.")
        if _optional_import_failed(probe_output):
            print(
                "[FindTrack AI] The web app will start, but AI features may be "
                "unavailable until the optional AI runtime is fixed."
            )
            print(probe_output, file=sys.stderr)
        return

    print("[FindTrack AI] Setting up Python dependencies; this may take a few minutes.")
    try:
        if new_environment or _torch_import_failed(probe_output):
            torch_install = ["install"]
            if not new_environment:
                torch_install.append("--force-reinstall")
            torch_install.extend(
                ["torch", "torchvision", "--index-url", CPU_TORCH_INDEX]
            )
            _run_pip(python, torch_install)

        _run_pip(python, ["install", "-r", str(requirements_file)])
    except subprocess.CalledProcessError:
        raise SystemExit(
            "Automatic dependency setup failed. Check your internet connection "
            "and rerun `python app.py`."
        ) from None

    runtime_ready, probe_output = _probe_runtime(python)
    if not runtime_ready:
        print(probe_output, file=sys.stderr)
        raise SystemExit(
            "A required Python package still cannot be imported. See the error "
            "above; the application was not started."
        )

    if _optional_import_failed(probe_output):
        print(
            "[FindTrack AI] Python web dependencies are ready, but the optional "
            "AI runtime could not be imported. The app will start with AI "
            "features unavailable; see the error below."
        )
        print(probe_output, file=sys.stderr)

    marker.parent.mkdir(parents=True, exist_ok=True)
    marker.write_text(fingerprint + "\n", encoding="ascii")
    print("[FindTrack AI] Required web dependencies are ready.")


def ensure_runtime() -> int | None:
    if sys.version_info < (3, 10):
        raise SystemExit("FindTrack AI requires Python 3.10 or newer.")

    new_environment = not ENV_DIR.exists()
    if new_environment:
        print(f"[FindTrack AI] Creating virtual environment: {ENV_DIR}")
        venv.EnvBuilder(with_pip=True).create(str(ENV_DIR))

    python = _environment_python(ENV_DIR)
    if not python.is_file():
        raise SystemExit(
            f"The project virtual environment is incomplete: {ENV_DIR}. "
            "Repair or remove that environment, then rerun `python app.py`."
        )

    if Path(sys.prefix).resolve() != ENV_DIR.resolve():
        print("[FindTrack AI] Restarting inside the project virtual environment.")
        return subprocess.call(
            [str(python), str(PROJECT_ROOT / "app.py"), *sys.argv[1:]],
            cwd=str(PROJECT_ROOT),
        )

    _ensure_dependencies(python, REQUIREMENTS_FILE, INSTALL_MARKER, new_environment)
    return None
