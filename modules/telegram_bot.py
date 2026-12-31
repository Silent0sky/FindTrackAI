"""Telegram Bot API integration: alerts to investigators, consented family
accounts and an optional public channel. Every send is logged with its result.
"""
import html
import logging
import os
import re

import requests

from database import db, get_setting, set_setting
from modules.utils import abs_upload_path, fmt_dt, utcnow_iso

logger = logging.getLogger("findtrack.telegram")

_TELEGRAM_SETTING_CONFIG = {
    "telegram_bot_token": "TELEGRAM_BOT_TOKEN",
    "telegram_investigator_chat_id": "TELEGRAM_INVESTIGATOR_CHAT_ID",
    "telegram_channel_id": "TELEGRAM_CHANNEL_ID",
    "telegram_channel_username": "TELEGRAM_CHANNEL_USERNAME",
    "telegram_public_app_url": "TELEGRAM_PUBLIC_APP_URL",
    "telegram_base_url": "TELEGRAM_BASE_URL",
    "channel_publish_enabled": "TELEGRAM_CHANNEL_PUBLISH_ENABLED",
    "notify_candidate": "TELEGRAM_NOTIFY_CANDIDATE",
    "notify_sighting": "TELEGRAM_NOTIFY_SIGHTING",
    "notify_family_case": "TELEGRAM_NOTIFY_FAMILY_CASE",
    "notify_status": "TELEGRAM_NOTIFY_STATUS",
    "notify_status_family": "TELEGRAM_NOTIFY_STATUS_FAMILY",
    "notify_camera_failure": "TELEGRAM_NOTIFY_CAMERA_FAILURE",
}


def _app_cfg():
    try:
        from flask import current_app
        return current_app.config
    except RuntimeError:
        from config import Config
        return vars(Config)


def _environment_setting(key):
    config_key = _TELEGRAM_SETTING_CONFIG.get(key)
    value = _app_cfg().get(config_key, "") if config_key else ""
    return str(value).strip() if value is not None else ""


def _telegram_setting(key, default=""):
    environment_value = _environment_setting(key)
    if key == "telegram_bot_token" and environment_value:
        return environment_value
    stored_value = get_setting(key, None)
    if stored_value not in (None, ""):
        return str(stored_value)
    return environment_value or default


def _send(chat_id, text, image_path=None, photo_parse_mode=None):
    """Send a message (optionally with photo). Returns 'sent' or 'failed: ...'.
    Never raises."""
    tok = _telegram_setting("telegram_bot_token")
    if not tok:
        _log_notification(chat_id, "skipped", text, "no bot token configured")
        return "skipped: no bot token"
    base = _telegram_setting("telegram_base_url", "https://api.telegram.org")
    try:
        if image_path:
            import os
            full = abs_upload_path(image_path)
            if os.path.isfile(full):
                with open(full, "rb") as f:
                    data = {"chat_id": chat_id, "caption": text[:1000]}
                    if photo_parse_mode:
                        data["parse_mode"] = photo_parse_mode
                    r = requests.post(f"{base}/bot{tok}/sendPhoto",
                                      data=data, files={"photo": f}, timeout=12)
            else:
                r = requests.post(f"{base}/bot{tok}/sendMessage",
                                  json={"chat_id": chat_id, "text": text,
                                        "parse_mode": "HTML"}, timeout=12)
        else:
            r = requests.post(f"{base}/bot{tok}/sendMessage",
                              json={"chat_id": chat_id, "text": text,
                                    "parse_mode": "HTML"}, timeout=12)
        if r.status_code == 200 and r.json().get("ok"):
            _log_notification(chat_id, "sent", text)
            return "sent"
        err = r.json().get("description", r.status_code)
        _log_notification(chat_id, "failed", text, str(err))
        return f"failed: {err}"
    except requests.RequestException as exc:
        _log_notification(chat_id, "failed", text, str(exc))
        return f"failed: {exc}"


def _log_notification(chat_id, status, text, error=""):
    try:
        db.execute("INSERT INTO notification_logs (channel, target_chat_id, event_type, "
                   "message_text, status, error_text) VALUES ('telegram',?,?,?,?,?)",
                   (chat_id or "", "message", text[:1500], status, error[:500]))
    except Exception:
        pass


def _enabled(kind):
    key = f"notify_{kind}"
    return _telegram_setting(key, "1") == "1"


def _targets(kind):
    """Chat IDs for an event kind: investigators always; family if consented; channel."""
    ids = []
    if _enabled(kind):
        rows = db.query("SELECT chat_id FROM telegram_accounts WHERE account_type="
                        "'investigator' AND is_enabled=1")
        ids += [r["chat_id"] for r in rows]
        inv = _telegram_setting("telegram_investigator_chat_id")
        if inv and inv not in ids:
            ids.append(inv)
    return ids


def notify_new_candidate(detection_id):
    """New possible AI candidate - investigator alert with evidence image."""
    row = db.query(
        "SELECT d.*, c.name AS camera_name, c.location AS camera_location, "
        "mp.case_code, mp.full_name FROM detections d "
        "JOIN cameras c ON c.id=d.camera_id "
        "JOIN missing_persons mp ON mp.id=d.missing_person_id WHERE d.id=?",
        (detection_id,), one=True)
    if not row:
        return
    text = (f"🚨 <b>POSSIBLE MATCH CANDIDATE</b>\n"
            f"Case: {row['case_code']} - {row['full_name']}\n"
            f"Camera: {row['camera_name']} ({row['camera_location'] or 'n/a'})\n"
            f"Time: {fmt_dt(row['created_at'])} UTC\n"
            f"Similarity: {row['similarity_score']:.3f} (visual only - NOT identity)\n"
            f"YOLO confidence: {row['detection_confidence']:.0%}\n"
            f"Review: http://localhost:5000/verification/")
    for chat in _targets("candidate"):
        _send(chat, text, row["crop_path"])


def notify_new_sighting(sighting_id):
    row = db.query("SELECT s.*, mp.case_code, mp.full_name FROM sightings s "
                   "LEFT JOIN missing_persons mp ON mp.id=s.missing_person_id "
                   "WHERE s.id=?", (sighting_id,), one=True)
    if not row:
        return
    text = (f"📍 <b>NEW SIGHTING REPORT</b>\n"
            f"Ticket: {row['ticket_code']}\n"
            f"Linked case: {row['case_code'] or 'unlinked'}"
            f"{(' - ' + row['full_name']) if row['full_name'] else ''}\n"
            f"Location: {row['location']}\nWhen: {row['seen_at']}\n"
            f"Review: http://localhost:5000/sightings/{sighting_id}")
    for chat in _targets("sighting"):
        _send(chat, text, row["image_path"] or None)


def notify_new_family_case(pid):
    if not _enabled("family_case"):
        return
    row = db.query("SELECT * FROM missing_persons WHERE id=?", (pid,), one=True)
    if not row:
        return
    text = (f"📝 <b>NEW FAMILY-SUBMITTED CASE</b>\n"
            f"{row['case_code']} - {row['full_name']}\n"
            f"Last seen: {row['last_seen_location']} on {row['last_seen_date']}\n"
            f"Awaiting approval: http://localhost:5000/missing-persons/{pid}")
    for chat in _targets("family_case"):
        _send(chat, text)


def notify_status_change(pid, new_status):
    """Case status change: family (consented) + investigators."""
    row = db.query("SELECT * FROM missing_persons WHERE id=?", (pid,), one=True)
    if not row:
        return
    label = new_status.replace("_", " ").title() if isinstance(new_status, str) else new_status
    if new_status == "sighting_verified":
        label = "Verified sighting received - under investigation"
    text = (f"🔔 <b>CASE UPDATE</b>\n{row['case_code']} - {row['full_name']}\n"
            f"Status: {label}\n"
            f"This is a status notice. AI similarity is never treated as identity.")
    targets = list(_targets("status"))
    if row["consent_family_notifications"] and _enabled("status_family"):
        direct_chat = (row.get("family_telegram_chat_id") or "").strip()
        if direct_chat:
            targets.append(direct_chat)
        fam = db.query("SELECT chat_id FROM telegram_accounts WHERE account_type='family' "
                       "AND user_id=? AND is_enabled=1 AND is_verified=1", (row["registered_by"],))
        targets += [r["chat_id"] for r in fam]
    for chat in set(targets):
        _send(chat, text)


def notify_camera_failure(camera_id, message):
    if not _enabled("camera_failure"):
        return
    row = db.query("SELECT name, location FROM cameras WHERE id=?", (camera_id,), one=True)
    if not row:
        return
    text = (f"⚠️ <b>CAMERA OFFLINE</b>\n{row['name']} "
            f"({row['location'] or 'n/a'})\n{message}")
    for chat in _targets("camera_failure"):
        _send(chat, text)


def notify_channel_publish(pid):
    """Publish an approved, consented notice to configured public channels."""
    if _telegram_setting("channel_publish_enabled", "0") != "1":
        return "skipped: channel publishing disabled"
    row = db.query("SELECT * FROM missing_persons WHERE id=?", (pid,), one=True)
    if not row:
        return "skipped: case missing"
    if row["status"] != "approved":
        return "skipped: case not approved"
    if not (row["is_public"] and row["consent_public_directory"]):
        return "skipped: no publication consent"
    chan = _telegram_setting("telegram_channel_id")
    rows = db.query("SELECT chat_id FROM telegram_accounts WHERE account_type='channel' "
                    "AND is_enabled=1")
    ids = list(dict.fromkeys([r["chat_id"] for r in rows] + ([chan] if chan else [])))
    if not ids:
        return "skipped: no channel configured"
    img = None
    im = db.query("SELECT file_path FROM missing_person_images WHERE missing_person_id=? "
                  "ORDER BY is_primary DESC, id LIMIT 1", (pid,), one=True)
    img = im["file_path"] if im else None
    case_url = f"{_public_app_url().rstrip('/')}/missing/{row['case_code']}"
    text = (f"<b>MISSING PERSON NOTICE</b>\n{html.escape(str(row['case_code']))}\n"
            f"Name: {html.escape(str(row['full_name'] or ''))}\n"
            f"Age: {html.escape(str(row['age'] or 'unknown'))}\n"
            f"Last seen: {html.escape(str(row['last_seen_location'] or 'unknown'))} "
            f"on {html.escape(str(row['last_seen_date'] or 'unknown'))}\n"
            f"Clothing: {html.escape(str(row['clothing_description'] or 'n/a'))}\n"
            f"<a href=\"{html.escape(case_url, quote=True)}\">Open public case</a>\n"
            f"(Shared with public-directory consent. Contact via authorized investigators.)")
    results = [_send(chat, text, img, photo_parse_mode="HTML") for chat in ids]
    return "; ".join(results)


# ------------------------------------------------------------------ settings UI
def telegram_settings_context():
    accounts = db.query("SELECT * FROM telegram_accounts ORDER BY id")
    toggles = {k: _telegram_setting(k, "1" if k != "channel_publish_enabled" else "0") == "1"
               for k in ("notify_candidate", "notify_sighting", "notify_family_case",
                         "notify_status", "notify_status_family", "notify_camera_failure",
                         "channel_publish_enabled")}
    logs = db.query("SELECT * FROM notification_logs ORDER BY id DESC LIMIT 50")
    token_source = ("environment" if _environment_setting("telegram_bot_token")
                    else "database" if get_setting("telegram_bot_token", "") else "")
    return {"settings": {
        "telegram_bot_token": "",
        "telegram_bot_token_configured": bool(_telegram_setting("telegram_bot_token")),
        "telegram_bot_token_source": token_source,
        "telegram_investigator_chat_id": _telegram_setting("telegram_investigator_chat_id"),
        "telegram_channel_id": _telegram_setting("telegram_channel_id"),
        "telegram_channel_username": _telegram_setting("telegram_channel_username"),
        "telegram_public_app_url": _telegram_setting(
            "telegram_public_app_url", _default_public_app_url()),
        "telegram_base_url": _telegram_setting("telegram_base_url"),
    }, "toggles": toggles, "accounts": accounts, "logs": logs}


def save_settings(form):
    mapping = {
        "telegram_bot_token": "telegram_bot_token",
        "telegram_investigator_chat_id": "telegram_investigator_chat_id",
        "telegram_channel_id": "telegram_channel_id",
        "telegram_channel_username": "telegram_channel_username",
        "telegram_public_app_url": "telegram_public_app_url",
        "telegram_base_url": "telegram_base_url",
    }
    for form_key, key in mapping.items():
        if form_key == "telegram_bot_token":
            token = (form.get(form_key) or "").strip()
            if token and not _environment_setting("telegram_bot_token"):
                set_setting(key, token)
        elif form_key in form:
            set_setting(key, (form.get(form_key) or "").strip())
    for key in ("notify_candidate", "notify_sighting", "notify_family_case",
                "notify_status", "notify_status_family", "notify_camera_failure",
                "channel_publish_enabled"):
        set_setting(key, "1" if form.get(key) else "0")


def test_bot(chat_id=None):
    chat = chat_id or _telegram_setting("telegram_investigator_chat_id")
    if not chat:
        return "failed: no chat id"
    return _send(chat, "✅ FindTrack AI test message - integration works.")


# ----------------------------------------------------------------- bot interaction
BOT_COMMANDS = [
    {"command": "start", "description": "Start FindTrack AI"},
    {"command": "id", "description": "Show your Telegram chat ID"},
    {"command": "cases", "description": "Browse public missing-person cases"},
    {"command": "channel", "description": "Join the public updates channel"},
    {"command": "report", "description": "Open the public sighting form"},
    {"command": "help", "description": "Show help and navigation"},
]


def configure_bot_menu():
    """Configure Telegram commands and the persistent menu."""
    tok = _telegram_setting("telegram_bot_token")
    if not tok:
        return "skipped: no bot token"
    base = _telegram_setting("telegram_base_url", "https://api.telegram.org")
    try:
        r = requests.post(f"{base}/bot{tok}/setMyCommands",
                          json={"commands": BOT_COMMANDS}, timeout=12)
        if r.status_code != 200 or not r.json().get("ok"):
            return f"failed: {r.json().get('description', r.status_code)}"
        return "configured"
    except requests.RequestException as exc:
        return f"failed: {exc}"


def _default_public_app_url():
    return os.environ.get("RENDER_EXTERNAL_URL", "").strip() or "https://127.0.0.1:5000"


def _public_app_url():
    url = _telegram_setting("telegram_public_app_url").strip()
    return url or _default_public_app_url()


def public_channel_url():
    username = _telegram_setting("telegram_channel_username").strip()
    if not username:
        channel_id = _telegram_setting("telegram_channel_id").strip()
        username = channel_id if channel_id.startswith("@") else ""
    if username.startswith("@"):
        username = username[1:]
    if not re.fullmatch(r"[A-Za-z0-9_]{5,32}", username):
        return ""
    return f"https://t.me/{username}"


def _channel_member(chat_id):
    """Require the user to join the public updates channel before bot data."""
    tok = _telegram_setting("telegram_bot_token")
    channel = _telegram_setting("telegram_channel_id")
    if not tok or not channel:
        return True
    base = _telegram_setting("telegram_base_url", "https://api.telegram.org")
    try:
        r = requests.post(f"{base}/bot{tok}/getChatMember",
                          json={"chat_id": channel, "user_id": chat_id}, timeout=12)
        if r.status_code != 200:
            return False
        status = r.json().get("result", {}).get("status", "")
        return status in ("member", "administrator", "creator")
    except requests.RequestException:
        return True


def _reply_keyboard():
    return {
        "keyboard": [
            [{"text": "📋 Public Cases"}, {"text": "📢 Join Channel"}],
            [{"text": "📝 Report Sighting"}, {"text": "ℹ️ Help"}],
            [{"text": "🆔 Show Chat ID"}],
        ],
        "resize_keyboard": True,
        "one_time_keyboard": False,
        "is_persistent": True,
    }


def _send_menu(chat_id, text):
    tok = _telegram_setting("telegram_bot_token")
    if not tok:
        return
    base = _telegram_setting("telegram_base_url", "https://api.telegram.org")
    requests.post(f"{base}/bot{tok}/sendMessage",
                  json={"chat_id": chat_id, "text": text,
                        "parse_mode": "HTML", "reply_markup": _reply_keyboard()},
                  timeout=12)


def _send_join_gate(chat_id):
    channel_url = public_channel_url()
    text = ("🔒 <b>Channel access required</b>\n\n"
            "Join the public updates channel, then return here and press "
            "<b>Public Cases</b>.")
    buttons = []
    if channel_url:
        buttons.append([{"text": "📢 Open public channel", "url": channel_url}])
    else:
        text += "\nThe public channel link is not configured yet."
    buttons.append([{"text": "✅ I joined - continue", "callback_data": "continue"}])
    base = _telegram_setting("telegram_base_url", "https://api.telegram.org")
    tok = _telegram_setting("telegram_bot_token")
    if not tok:
        return
    requests.post(f"{base}/bot{tok}/sendMessage",
                  json={"chat_id": chat_id, "text": text, "parse_mode": "HTML",
                        "reply_markup": {"inline_keyboard": buttons}},
                  timeout=12)


def _send_cases(chat_id):
    rows = db.query(
        "SELECT mp.case_code, mp.full_name, mp.age, mp.last_seen_location, mp.status "
        "FROM missing_persons mp "
        "WHERE mp.is_public=1 "
        "AND mp.status IN ('approved','under_investigation','possible_match') "
        "ORDER BY mp.updated_at DESC LIMIT 10")
    if not rows:
        _send_menu(chat_id, "📋 <b>Public cases</b>\n\nNo public cases are available right now.")
        return
    text = "📋 <b>Public missing-person cases</b>\n\n"
    buttons = []
    for row in rows:
        text += (f"• <b>{row['case_code']}</b> — {row['full_name']}\n"
                 f"  Age: {row['age'] or 'unknown'} · {row['last_seen_location'] or 'location unknown'}\n")
        buttons.append([{"text": f"Open {row['case_code']}", "callback_data": f"case:{row['case_code']}"}])
    base = _public_app_url()
    buttons.append([{"text": "🌐 Open public directory", "url": f"{base.rstrip('/')}/missing"}])
    tok = _telegram_setting("telegram_bot_token")
    api = _telegram_setting("telegram_base_url", "https://api.telegram.org")
    requests.post(f"{api}/bot{tok}/sendMessage",
                  json={"chat_id": chat_id, "text": text, "parse_mode": "HTML",
                        "reply_markup": {"inline_keyboard": buttons}},
                  timeout=12)


def _send_case(chat_id, case_code):
    row = db.query(
        "SELECT mp.*, i.file_path AS primary_image "
        "FROM missing_persons mp "
        "LEFT JOIN missing_person_images i ON i.missing_person_id=mp.id AND i.is_primary=1 "
        "WHERE mp.case_code=? AND mp.is_public=1 "
        "AND mp.status IN ('approved','under_investigation','possible_match')",
        (case_code,), one=True)
    if not row:
        _send_menu(chat_id, "Case not found or not publicly available.")
        return
    text = (f"🆔 <b>{row['case_code']} - {row['full_name']}</b>\n"
            f"Status: {row['status'].replace('_', ' ').title()}\n"
            f"Age: {row['age'] or 'unknown'} · Gender: {row['gender'] or 'unknown'}\n"
            f"Last seen: {row['last_seen_location'] or 'unknown'} on {row['last_seen_date'] or 'unknown'}\n"
            f"Clothing: {row['clothing_description'] or 'not provided'}\n"
            f"Identifying features: {row['identifying_description'] or 'not provided'}\n"
            f"AI similarity is not proof of identity.")
    base = _public_app_url()
    inline = {"inline_keyboard": [
        [{"text": "🌐 Open full public case", "url": f"{base.rstrip('/')}/missing/{case_code}"},
         {"text": "📝 Report sighting", "callback_data": "report"}],
        [{"text": "📋 Back to cases", "callback_data": "cases"}],
    ]}
    tok = _telegram_setting("telegram_bot_token")
    api = _telegram_setting("telegram_base_url", "https://api.telegram.org")
    requests.post(f"{api}/bot{tok}/sendMessage",
                  json={"chat_id": chat_id, "text": text, "parse_mode": "HTML",
                        "reply_markup": inline},
                  timeout=12)


def _handle_user_command(chat_id, text):
    command = (text or "").strip()
    lower = command.lower()
    if lower.startswith("/start"):
        db.execute(
            "INSERT INTO telegram_accounts (label, chat_id, account_type, is_verified, is_enabled) "
            "VALUES (?,?,?,?,?) "
            "ON CONFLICT(chat_id) DO UPDATE SET is_enabled=1",
            (f"Telegram User {chat_id}", str(chat_id), "family", 1, 1))
        _send_menu(
            chat_id,
            "👋 <b>Welcome to FindTrack AI!</b>\n\n"
            f"Your Telegram chat ID: <code>{chat_id}</code>\n\n"
            "Use <b>Show Chat ID</b> anytime to see it again.",
        )
        if not _channel_member(chat_id):
            _send_join_gate(chat_id)
        else:
            _send_cases(chat_id)
        return
    if lower in ("🆔 show chat id", "/id", "id", "show chat id"):
        _send_menu(chat_id, f"🆔 Your Telegram chat ID: <code>{chat_id}</code>")
        return
    if lower in ("📋 public cases", "/cases", "/case", "cases"):
        if not _channel_member(chat_id):
            _send_join_gate(chat_id)
        else:
            _send_cases(chat_id)
        return
    if lower in ("📢 join channel", "/channel", "channel"):
        channel_url = public_channel_url()
        if channel_url:
            _send_menu(
                chat_id,
                f"📢 <b>Public channel</b>\n\n"
                f"<a href=\"{channel_url}\">Join the channel on Telegram</a>",
            )
        else:
            _send_menu(chat_id, "The public Telegram channel is not configured yet.")
        return
    if lower in ("📝 report sighting", "/report", "report"):
        base = _public_app_url()
        _send_menu(chat_id, f"📝 <b>Report a sighting</b>\n\nSubmit safely here:\n{base.rstrip('/')}/sighting")
        return
    if lower in ("ℹ️ help", "/help", "help"):
        _send_menu(chat_id, (
            "ℹ️ <b>FindTrack AI Bot</b>\n\n"
            "Use the menu to show your chat ID, browse public cases, join updates, "
            "or report a sighting.\n"
            "AI similarity is never proof of identity."
        ))
        return
    _send_menu(chat_id, "Use the menu buttons below or send /help.")


def poll_telegram_updates(app):
    """Poll Telegram getUpdates and power the bot menu on a LAN/self-hosted server."""
    configure_bot_menu()
    while True:
        try:
            tok = _telegram_setting("telegram_bot_token")
            if not tok:
                __import__("time").sleep(5)
                continue
            offset = int(get_setting("telegram_poll_offset", "0") or "0")
            base = _telegram_setting("telegram_base_url", "https://api.telegram.org")
            r = requests.post(f"{base}/bot{tok}/getUpdates",
                              json={"offset": offset, "timeout": 20,
                                    "allowed_updates": ["message", "callback_query"]},
                              timeout=30)
            if r.status_code != 200:
                __import__("time").sleep(5)
                continue
            payload = r.json()
            if not payload.get("ok"):
                __import__("time").sleep(5)
                continue
            with app.app_context():
                for update in payload.get("result", []):
                    offset = max(offset, int(update["update_id"]) + 1)
                    set_setting("telegram_poll_offset", str(offset))
                    if "callback_query" in update:
                        cq = update["callback_query"]
                        chat_id = cq.get("message", {}).get("chat", {}).get("id")
                        data = cq.get("data") or ""
                        if chat_id:
                            if data == "continue" or data == "cases":
                                if not _channel_member(chat_id):
                                    _send_join_gate(chat_id)
                                else:
                                    _send_cases(chat_id)
                            elif data == "report":
                                base_url = _public_app_url()
                                _send_menu(chat_id, f"📝 Report a sighting:\n{base_url.rstrip('/')}/sighting")
                            elif data.startswith("case:"):
                                _send_case(chat_id, data.split(":", 1)[1])
                        continue
                    message = update.get("message") or {}
                    chat_id = message.get("chat", {}).get("id")
                    text = message.get("text") or ""
                    if chat_id:
                        _handle_user_command(chat_id, text)
        except Exception as exc:
            logger.warning("Telegram polling error: %s", exc)
            __import__("time").sleep(5)
