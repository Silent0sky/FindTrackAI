"""
FindTrack AI - health checks shared by health_check.bat and install.bat.
Checks: Apache, MySQL, FastAPI AI service, GPU/CUDA, Telegram bot,
storage availability. Prints a readable report and returns a non-zero
exit code when something critical is down (unless --warn-only).
"""
import json
import os
import subprocess
import sys
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "python-ai"))
try:
    from dotenv import load_dotenv

    load_dotenv(ROOT / "config" / ".env", override=False)
except ImportError:
    pass

OK, BAD, WARN = "OK", "PROBLEM", "WARN"


def http_status(url: str, timeout: int = 8, headers: dict | None = None):
    try:
        request = urllib.request.Request(url, headers=headers or {})
        with urllib.request.urlopen(request, timeout=timeout) as res:
            return res.status, res.read()[:4000]
    except Exception as exc:
        return None, str(exc)


def check_apache() -> tuple:
    host = os.environ.get("AI_HOST", "127.0.0.1")
    status, body = http_status(f"http://localhost/", 6)
    if status == 200:
        return OK, "Apache answering on port 80"
    return BAD, f"no HTTP 200 from http://localhost/ ({body})"


def check_mysql() -> tuple:
    try:
        import pymysql

        conn = pymysql.connect(
            host=os.environ.get("DB_HOST", "127.0.0.1"),
            port=int(os.environ.get("DB_PORT", "3306")),
            user=os.environ.get("DB_USER", "root"),
            password=os.environ.get("DB_PASSWORD", ""),
            database=os.environ.get("DB_NAME", "findtrack"),
            connect_timeout=6,
        )
        with conn.cursor() as cur:
            cur.execute("SELECT COUNT(*) FROM information_schema.tables WHERE table_schema = DATABASE()")
            tables = cur.fetchone()[0]
            cur.execute("SELECT COUNT(*) FROM users")
            users = cur.fetchone()[0]
        conn.close()
        if tables < 22:
            return WARN, f"connected but only {tables}/22 tables - import findtrack.sql"
        return OK, f"connected, {tables} tables, {users} users"
    except Exception as exc:
        return BAD, f"connection failed: {exc}"


def check_ai() -> tuple:
    status, body = http_status("http://127.0.0.1:8001/health", 8)
    if status != 200:
        return BAD, f"FastAPI not reachable on 127.0.0.1:8001 ({body})"
    try:
        data = json.loads(body.decode())
    except Exception:
        return WARN, "reachable but returned unreadable health JSON"
    models = data.get("models", {})
    device = data.get("device", {})
    parts = [
        "models yolo=" + ("ready" if models.get("yolo", {}).get("ready") else "NOT-READY"),
        "features=" + str(models.get("features", {}).get("method")),
        "device=" + str(device.get("detector_device")),
        "cuda=" + ("yes" if device.get("cuda_available") else "no"),
    ]
    if not models.get("yolo", {}).get("ready"):
        return WARN, "service up, model still loading or failed - " + ", ".join(parts)
    return OK, ", ".join(parts)


def check_gpu() -> tuple:
    try:
        import torch

        if torch.cuda.is_available():
            return OK, f"CUDA available: {torch.cuda.get_device_name(0)}"
        return WARN, "torch works but CUDA unavailable - CPU inference mode"
    except ImportError:
        return BAD, "PyTorch not installed in the project venv"
    except Exception as exc:
        return BAD, f"torch error: {exc}"


def check_telegram() -> tuple:
    token = os.environ.get("TELEGRAM_BOT_TOKEN", "")
    if not token or ":" not in token:
        return WARN, "TELEGRAM_BOT_TOKEN missing in config/.env (bot cannot start)"
    bot_script = ROOT / "telegram-bot" / "bot.py"
    if not bot_script.exists():
        return BAD, "telegram-bot/bot.py missing"
    # is a bot process running? (searches only for OUR bot, not any python)
    pattern = "findtrack" if sys.platform != "win32" else "FindTrackAI\\telegram-bot\\bot.py"
    try:
        if sys.platform == "win32":
            out = subprocess.run(
                ["wmic", "process", "where", f"commandline like '%{pattern}%'", "get", "processid"],
                capture_output=True, text=True, timeout=15,
                creationflags=0x08000000,
            ).stdout
            if out and out.strip().splitlines()[1:]:
                return OK, "token configured, bot process running"
        else:
            out = subprocess.run(["pgrep", "-f", "telegram-bot/bot.py"], capture_output=True, text=True)
            if out.stdout.strip():
                return OK, "token configured, bot process running"
        return WARN, "token configured but bot process NOT running - run start.bat"
    except Exception as exc:
        return WARN, f"could not check process list: {exc}"


def check_storage() -> tuple:
    dirs = ["storage/private/cases", "storage/private/sightings", "storage/private/ai_crops",
            "storage/private/ai_index", "storage/temporary/uploads", "storage/temporary/jobs", "storage/logs"]
    missing = []
    for d in dirs:
        p = ROOT / d
        if not p.is_dir():
            p.mkdir(parents=True, exist_ok=True)
        if not p.is_dir():
            missing.append(d)
    try:
        probe = ROOT / "storage" / "logs" / ".health_probe"
        probe.write_text("ok")
        probe.unlink()
        writable = True
    except OSError:
        writable = False
    if missing or not writable:
        return BAD, f"missing={missing} writable={writable}"
    import shutil as _sh

    free_gb = _sh.disk_usage(ROOT).free / 1024**3
    return OK, f"all private storage dirs present and writable, {free_gb:.1f} GB free"


CHECKS = {
    "Apache (port 80)": check_apache,
    "MySQL (port 3306)": check_mysql,
    "AI FastAPI (port 8001)": check_ai,
    "GPU / CUDA": check_gpu,
    "Telegram bot": check_telegram,
    "Storage": check_storage,
}


def main() -> int:
    warn_only = "--warn-only" in sys.argv
    print("=" * 72)
    print("FindTrack AI - HEALTH CHECK")
    print("=" * 72)
    failures = 0
    for name, fn in CHECKS.items():
        try:
            status, detail = fn()
        except Exception as exc:
            status, detail = BAD, f"check crashed: {exc}"
        marker = {"OK": "[ OK ]", "WARN": "[WARN]", "PROBLEM": "[FAIL]"}[status]
        print(f"{marker} {name:26} {detail}")
        if status == BAD:
            failures += 1
    print("=" * 72)
    if failures and not warn_only:
        print(f"{failures} critical check(s) failed. See documentation\\TROUBLESHOOTING.md")
        return 1
    print("Health check finished.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
