"""
FindTrack AI - generate config/.env from config/.env.example on first install.
Generates a random AI_API_KEY. Never overwrites an existing .env.
"""
import secrets
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ENV_EXAMPLE = ROOT / "config" / ".env.example"
ENV_FILE = ROOT / "config" / ".env"


def main() -> int:
    if ENV_FILE.exists():
        print("ENV_EXISTS=true")
        print(f"# .env already present at {ENV_FILE} - keeping it")
        return 0
    if not ENV_EXAMPLE.exists():
        print("ERROR: config/.env.example is missing from the project.", file=sys.stderr)
        return 1

    text = ENV_EXAMPLE.read_text(encoding="utf-8")
    key = secrets.token_hex(32)
    text = text.replace("AI_API_KEY=CHANGE_ME_INSTALLER_GENERATES", f"AI_API_KEY={key}")
    ENV_FILE.write_text(text, encoding="utf-8")
    print("ENV_CREATED=true")
    print(f"AI_API_KEY={key[:8]}...{key[-4:]} (full key written to config/.env)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
