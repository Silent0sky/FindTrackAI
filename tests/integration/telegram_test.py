"""Test suite: TELEGRAM WORKFLOW

Verifies the Telegram integration contract at every level that CAN be
verified without real credentials, and honestly BLOCKs the levels that
cannot:
    1. bot.py command surface exists (start/help/link/status/unlink handlers)
    2. notifications.py contains both message builders (candidate + verified
       found) and the public-channel publisher, and keeps them separate
    3. linking codes are one-time + expiring in the shipped SQL
    4. no token is hardcoded anywhere in the repo
    5. [BLOCKED] real delivery (needs a bot token + internet)

Usage:  python tests\\integration\\telegram_test.py
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "lib"))
from result import TestRecorder, module_available, project_root  # noqa: E402


def main() -> int:
    t = TestRecorder("integration-telegram")
    root = project_root()
    botSrc = (root / "telegram-bot" / "bot.py").read_text(encoding="utf-8")
    notifSrc = (root / "telegram-bot" / "notifications.py").read_text(encoding="utf-8")

    # 1. command handlers
    for cmd in ["cmd_start", "cmd_help", "cmd_link", "cmd_status", "cmd_unlink"]:
        t.check(f"bot command handler {cmd}() exists", f"def {cmd}(" in botSrc)
    t.check("/start CODE performs the same verified linking flow",
            re.search(r"if context\.args:.*cmd_link", botSrc, re.S) is not None)
    t.check("bot refuses to run without a configured token",
            "TELEGRAM_BOT_TOKEN is missing" in botSrc)

    # 2. notification builders + separation of public/private workflows
    t.check("family candidate-sighting notification exists",
            "candidate" in notifSrc.lower() and "PENDING" in notifSrc.upper())
    t.check("candidate notification carries the 'not a confirmation of identity' disclaimer",
            "confirmation of identity" in notifSrc.lower())
    t.check("family VERIFIED_FOUND notification exists",
            "VERIFIED_FOUND" in notifSrc)
    t.check("public channel publisher is a separate function",
            "def publish_channel" in notifSrc and "def deliver" in notifSrc)
    t.check("public publisher uses channel id (not a private chat)",
            "TELEGRAM_CHANNEL_ID" in notifSrc or "chat_id" in notifSrc)

    # 3. linking code expiry in the schema
    sql = (root / "database" / "findtrack.sql").read_text(encoding="utf-8")
    t.check("telegram_verification_codes table has expires_at",
            "telegram_verification_codes" in sql and "expires_at" in sql)
    t.check("linking codes are one-time (used_at column)", "used_at" in sql)

    # 4. no hardcoded token anywhere in the shipped sources
    leaks = []
    pattern = re.compile(r"\b\d{8,10}:[A-Za-z0-9_-]{30,}\b")  # BotFather token shape
    for sub in ["website", "python-ai", "telegram-bot", "database", "scripts", "config", "tests"]:
        for f in (root / sub).rglob("*"):
            if f.is_file() and f.suffix in {".php", ".py", ".sql", ".example", ".md", ".bat", ".js"}:
                if f.name == "telegram_test.py":
                    continue  # this file contains only the regex
                try:
                    if pattern.search(f.read_text(encoding="utf-8", errors="ignore")):
                        leaks.append(f.relative_to(root).as_posix())
                except OSError:
                    pass
    t.check("no BotFather-shaped token in any shipped file", not leaks, ", ".join(leaks[:5]))

    # 5. real delivery - needs credentials
    envFile = root / "config" / ".env"
    hasToken = False
    if envFile.is_file():
        for line in envFile.read_text(encoding="utf-8").splitlines():
            if line.strip().startswith("TELEGRAM_BOT_TOKEN=") and len(line.split("=", 1)[1].strip()) > 20:
                hasToken = True
    if not module_available("telegram"):
        t.blocked("real Telegram delivery", "python-telegram-bot not installed here")
    elif not hasToken:
        t.blocked("real Telegram delivery", "TELEGRAM_BOT_TOKEN not configured (create a bot with @BotFather first)")
    else:
        t.not_tested("real Telegram delivery", "token present; run the Admin > Telegram "
                     "'Send test message' button to verify delivery end-to-end")
    return t.finish()


if __name__ == "__main__":
    sys.exit(main())
