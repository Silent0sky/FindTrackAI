"""
FindTrack AI - Telegram bot database helpers (PyMySQL, read/write MySQL).

The bot polls the `notifications` table for PENDING Telegram rows, renders
them and delivers them to the linked chat_id in `telegram_accounts`.
Verification codes created by the PHP portal live in `telegram_verification_codes`.
"""
import json
import logging
from datetime import datetime
from pathlib import Path
from typing import Optional

import pymysql

logger = logging.getLogger("findtrack.bot.db")

# config/.env is loaded by bot.py via settings (shared with python-ai)
PROJECT_ROOT = Path(__file__).resolve().parents[1]
try:
    from dotenv import load_dotenv

    load_dotenv(PROJECT_ROOT / "config" / ".env", override=False)
except ImportError:
    pass

import os  # noqa: E402  (after dotenv load)


def connect():
    """Open a short-lived MySQL connection. XAMPP MariaDB: host 127.0.0.1:3306."""
    return pymysql.connect(
        host=os.environ.get("DB_HOST", "127.0.0.1"),
        port=int(os.environ.get("DB_PORT", "3306")),
        user=os.environ.get("DB_USER", "root"),
        password=os.environ.get("DB_PASSWORD", ""),
        database=os.environ.get("DB_NAME", "findtrack"),
        charset="utf8mb4",
        cursorclass=pymysql.cursors.DictCursor,
        autocommit=True,
        connect_timeout=8,
    )


def verify_link_code(code: str) -> Optional[dict]:
    """Consume a one-time verification code if valid and unexpired.
    Returns {user_id, chat placeholder} or None."""
    code = (code or "").strip()
    if not code:
        return None
    try:
        with connect() as conn, conn.cursor() as cur:
            cur.execute(
                "SELECT id, user_id, expires_at, used_at FROM telegram_verification_codes "
                "WHERE code = %s LIMIT 1",
                (code,),
            )
            row = cur.fetchone()
            if not row or row["used_at"] is not None:
                return None
            if row["expires_at"] and row["expires_at"] < datetime.now():
                return None
            cur.execute(
                "UPDATE telegram_verification_codes SET used_at = NOW() WHERE id = %s",
                (row["id"],),
            )
            return {"user_id": row["user_id"]}
    except pymysql.MySQLError as exc:
        logger.error("verify_link_code failed: %s", exc)
        return None


def link_account(user_id: int, chat_id: str, username: Optional[str]) -> bool:
    """Link a user to a Telegram chat (one chat per user, one user per chat)."""
    try:
        with connect() as conn, conn.cursor() as cur:
            cur.execute(
                "INSERT INTO telegram_accounts (user_id, chat_id, username, is_active) "
                "VALUES (%s, %s, %s, 1) "
                "ON DUPLICATE KEY UPDATE chat_id = VALUES(chat_id), username = VALUES(username), "
                "is_active = 1, linked_at = NOW()",
                (user_id, str(chat_id), username or ""),
            )
            cur.execute("SELECT full_name FROM users WHERE id = %s", (user_id,))
            name = (cur.fetchone() or {}).get("full_name", "")
            payload = json.dumps({"event": "ACCOUNT_LINKED", "user": name})
            cur.execute(
                "INSERT INTO notifications (user_id, channel, event_type, subject, payload_json, status) "
                "VALUES (%s, 'IN_APP', 'ACCOUNT_LINKED', %s, %s, 'PENDING')",
                (user_id, "Telegram account linked", payload),
            )
            return True
    except pymysql.MySQLError as exc:
        logger.error("link_account failed: %s", exc)
        return False


def unlink_account(chat_id: str) -> bool:
    try:
        with connect() as conn, conn.cursor() as cur:
            cur.execute("DELETE FROM telegram_accounts WHERE chat_id = %s", (str(chat_id),))
            return cur.rowcount > 0
    except pymysql.MySQLError as exc:
        logger.error("unlink_account failed: %s", exc)
        return False


def get_account_by_chat(chat_id: str) -> Optional[dict]:
    try:
        with connect() as conn, conn.cursor() as cur:
            cur.execute(
                "SELECT t.*, u.full_name FROM telegram_accounts t "
                "JOIN users u ON u.id = t.user_id WHERE t.chat_id = %s LIMIT 1",
                (str(chat_id),),
            )
            return cur.fetchone()
    except pymysql.MySQLError as exc:
        logger.error("get_account_by_chat failed: %s", exc)
        return None


def get_cases_for_user(user_id: int) -> list:
    """Cases a user may see via /status: linked family cases + assigned cases."""
    try:
        with connect() as conn, conn.cursor() as cur:
            cur.execute(
                "(SELECT c.id, c.case_code, c.person_full_name, c.status, 'FAMILY' AS link_kind "
                " FROM missing_person_cases c JOIN family_case_links f ON f.case_id = c.id "
                " WHERE f.user_id = %s) "
                "UNION "
                "(SELECT c.id, c.case_code, c.person_full_name, c.status, 'OFFICER' AS link_kind "
                " FROM missing_person_cases c WHERE c.assigned_officer = %s) "
                "ORDER BY case_code LIMIT 20",
                (user_id, user_id),
            )
            return cur.fetchall()
    except pymysql.MySQLError as exc:
        logger.error("get_cases_for_user failed: %s", exc)
        return []


def fetch_pending_notifications(limit: int = 5) -> list:
    """Notifications waiting to be sent, with the chat to deliver to."""
    try:
        with connect() as conn, conn.cursor() as cur:
            cur.execute(
                "SELECT n.id, n.event_type, n.subject, n.payload_json, n.created_at, "
                "       t.chat_id, u.full_name "
                "FROM notifications n "
                "JOIN telegram_accounts t ON t.id = n.telegram_account_id AND t.is_active = 1 "
                "LEFT JOIN users u ON u.id = n.user_id "
                "WHERE n.channel = 'TELEGRAM' AND n.status = 'PENDING' "
                "ORDER BY n.id ASC LIMIT %s",
                (limit,),
            )
            return cur.fetchall()
    except pymysql.MySQLError as exc:
        logger.error("fetch_pending_notifications failed: %s", exc)
        return []


def mark_notification(notification_id: int, status: str, error: Optional[str] = None) -> None:
    try:
        with connect() as conn, conn.cursor() as cur:
            cur.execute(
                "UPDATE notifications SET status = %s, error_message = %s, sent_at = %s WHERE id = %s",
                (status, error, datetime.now() if status == "SENT" else None, notification_id),
            )
    except pymysql.MySQLError as exc:
        logger.error("mark_notification failed: %s", exc)


# ---------------------------------------------------------------------------
# TELEGRAM SETTINGS (admin UI / .env fallback) + PUBLIC CHANNEL PUBLICATIONS
# ---------------------------------------------------------------------------

def get_setting(key: str, default: str = "") -> str:
    """Read a setting from telegram_settings; fall back to the .env value."""
    try:
        with connect() as conn, conn.cursor() as cur:
            cur.execute("SELECT setting_value FROM telegram_settings WHERE setting_key = %s", (key,))
            row = cur.fetchone()
            if row and row["setting_value"]:
                return str(row["setting_value"])
    except pymysql.MySQLError as exc:
        logger.warning("get_setting(%s) failed: %s", key, exc)
    return os.environ.get(key, default)


def channel_config() -> Optional[dict]:
    """Public channel configuration: chat id + enabled flag (or None)."""
    chat_id = get_setting("TELEGRAM_CHANNEL_ID", "")
    enabled = get_setting("TELEGRAM_PUBLIC_ENABLED", "1") == "1"
    if not chat_id or not enabled:
        return None
    return {"chat_id": chat_id}


def fetch_pending_publications(limit: int = 3) -> list:
    """PENDING public channel announcements (oldest first, retry-safe)."""
    try:
        with connect() as conn, conn.cursor() as cur:
            cur.execute(
                "SELECT p.id, p.case_id, p.announcement_type, p.caption, p.media_file_id, p.attempts, "
                "       m.storage_path, m.mime_type "
                "FROM telegram_publications p "
                "LEFT JOIN media_files m ON m.id = p.media_file_id "
                "WHERE p.status = 'PENDING' AND p.attempts < 5 "
                "ORDER BY p.id ASC LIMIT %s",
                (limit,),
            )
            return cur.fetchall()
    except pymysql.MySQLError as exc:
        logger.error("fetch_pending_publications failed: %s", exc)
        return []


def mark_publication(publication_id: int, status: str, message_id: Optional[str] = None,
                     error: Optional[str] = None) -> None:
    try:
        with connect() as conn, conn.cursor() as cur:
            if status == "PENDING":  # retry path: count the failed attempt
                cur.execute(
                    "UPDATE telegram_publications SET status = 'PENDING', attempts = attempts + 1, "
                    "last_error = %s WHERE id = %s",
                    (error, publication_id),
                )
            else:
                cur.execute(
                    "UPDATE telegram_publications SET status = %s, telegram_message_id = %s, "
                    "last_error = %s, sent_at = %s WHERE id = %s",
                    (status, message_id, error,
                     datetime.now() if status == "SENT" else None, publication_id),
                )
    except pymysql.MySQLError as exc:
        logger.error("mark_publication failed: %s", exc)
