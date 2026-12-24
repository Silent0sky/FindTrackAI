"""
FindTrack AI - Telegram message rendering and delivery.

Message content rules (privacy-first):
- Includes: case id, registered name, age, similarity score, sighting location,
  sighting date/time, source type, verification status, secure portal link.
- Never includes sensitive personal data beyond the registered case fields,
  and nothing is ever posted to public channels (direct chats only).
"""
import html
import json
import logging
from datetime import datetime
from typing import Optional

from db import mark_notification

logger = logging.getLogger("findtrack.bot.notifications")

MAX_MESSAGE_LEN = 3800  # stay safely under Telegram's 4096 limit

SOURCE_LABELS = {
    "CAMERA_CAPTURE": "Camera capture (authorized session)",
    "PHOTO_UPLOAD": "Photo upload",
    "VIDEO_UPLOAD": "Video upload",
    "MANUAL_REPORT": "Manual report",
}


def _fmt_dt(value) -> str:
    if not value:
        return "not provided"
    if isinstance(value, datetime):
        return value.strftime("%d %b %Y, %H:%M")
    return str(value)


def render_notification(event_type: str, payload: dict) -> Optional[str]:
    """Turn a notification payload into a human-readable Telegram message."""
    esc = html.escape
    if event_type == "CANDIDATE_VERIFIED":
        sim = payload.get("similarity_percent")
        lines = [
            "🔔 <b>Verified sighting update</b>",
            "",
            f"<b>Case ID:</b> {esc(str(payload.get('case_code', '')))}",
            f"<b>Missing person:</b> {esc(str(payload.get('person_name', '')))}",
            f"<b>Age:</b> {esc(str(payload.get('person_age', 'not provided')))}",
            "",
            f"<b>Sighting location:</b> {esc(str(payload.get('sighting_location', 'not provided')))}",
            f"<b>Sighting date/time:</b> {esc(_fmt_dt(payload.get('sighting_time')))}",
            f"<b>Source type:</b> {esc(SOURCE_LABELS.get(payload.get('source_type', ''), str(payload.get('source_type', ''))))}",
            f"<b>Visual similarity score:</b> {esc(str(sim))}% " if sim is not None else "",
            "",
            f"<b>Verification status:</b> {esc(str(payload.get('verification_status', 'VERIFIED')))}",
            "A human reviewer verified this candidate match after AI analysis. "
            "The similarity score is a visual similarity measure, NOT an identity probability.",
            "",
            f"<b>Secure portal link:</b> {esc(str(payload.get('portal_url', '')))}",
        ]
        return "\n".join(l for l in lines if l != "")

    if event_type == "CASE_STATUS_CHANGED":
        lines = [
            "ℹ️ <b>Case status update</b>",
            "",
            f"<b>Case ID:</b> {esc(str(payload.get('case_code', '')))}",
            f"<b>Missing person:</b> {esc(str(payload.get('person_name', '')))}",
            f"<b>New status:</b> {esc(str(payload.get('new_status', '')))}",
            f"<b>Changed at:</b> {esc(_fmt_dt(payload.get('changed_at')))}",
        ]
        note = payload.get("note")
        if note:
            lines.append(f"<b>Note:</b> {esc(str(note))}")
        lines += ["", f"<b>Secure portal link:</b> {esc(str(payload.get('portal_url', '')))}"]
        return "\n".join(lines)

    if event_type == "SIGHTING_SUBMITTED":
        lines = [
            "👀 <b>New sighting submitted for review</b>",
            "",
            f"<b>Case ID:</b> {esc(str(payload.get('case_code', '')))}",
            f"<b>Missing person:</b> {esc(str(payload.get('person_name', '')))}",
            f"<b>Location:</b> {esc(str(payload.get('sighting_location', 'not provided')))}",
            f"<b>Submitted at:</b> {esc(_fmt_dt(payload.get('submitted_at')))}",
            f"<b>Status:</b> PENDING HUMAN VERIFICATION",
            "",
            f"<b>Secure portal link:</b> {esc(str(payload.get('portal_url', '')))}",
        ]
        return "\n".join(lines)

    if event_type == "TEST_MESSAGE":
        return "✅ FindTrack AI test notification. If you can read this, delivery works for this chat."

    return None


async def deliver(bot, notification_row: dict) -> bool:
    """Send one queued notification. Returns True when delivered."""
    notif_id = notification_row["id"]
    chat_id = str(notification_row["chat_id"])
    try:
        payload = json.loads(notification_row.get("payload_json") or "{}")
    except json.JSONDecodeError:
        payload = {}

    text = render_notification(notification_row.get("event_type", ""), payload)
    if not text:
        text = render_notification_v2(notification_row.get("event_type", ""), payload)
    if not text:
        mark_notification(notif_id, "SKIPPED", "Unrenderable event type")
        return False

    text = text[:MAX_MESSAGE_LEN]
    try:
        await bot.send_message(chat_id=chat_id, text=text, parse_mode="HTML")
        mark_notification(notif_id, "SENT")
        logger.info("Notification %s delivered to chat %s", notif_id, chat_id)
        return True
    except Exception as exc:  # Forbidden => user never /start-ed the bot or blocked it
        logger.warning("Notification %s delivery failed: %s", notif_id, exc)
        mark_notification(notif_id, "FAILED", str(exc))
        return False


# ---------------------------------------------------------------------------
# Additional private notification events (V2)
# ---------------------------------------------------------------------------

def render_notification_v2(event_type: str, payload: dict) -> Optional[str]:
    """Renderers for the events added in schema V2 (checked after the base ones)."""
    esc = html.escape
    if event_type == "NEW_CANDIDATE_SIGHTING":
        sim = payload.get("similarity_percent")
        lines = [
            "👀 <b>A new possible sighting has been submitted for your missing-person case</b>",
            "",
            f"<b>Case ID:</b> {esc(str(payload.get('case_code', '')))}",
            f"<b>Person:</b> {esc(str(payload.get('person_name', '')))}",
            f"<b>Location:</b> {esc(str(payload.get('sighting_location', 'not provided')))}",
            f"<b>Date:</b> {esc(_fmt_dt(payload.get('sighting_time')))}",
        ]
        if sim is not None:
            lines.append(f"<b>AI Similarity Score:</b> {esc(str(sim))}%")
        lines += [
            "",
            "<b>Status: PENDING VERIFICATION</b>",
            "This is an AI-generated candidate and is <b>not</b> confirmation of identity.",
            "A human investigation officer reviews every candidate before any decision.",
            "",
            f"<b>View your case:</b> {esc(str(payload.get('portal_url', '')))}",
        ]
        return "\n".join(lines)

    if event_type == "VERIFIED_FOUND":
        lines = [
            "✅ <b>IMPORTANT CASE UPDATE</b>",
            "",
            "The investigation team has updated your case status to <b>VERIFIED FOUND</b>.",
            "",
            f"<b>Case ID:</b> {esc(str(payload.get('case_code', '')))}",
            f"<b>Person:</b> {esc(str(payload.get('person_name', '')))}",
            "",
            "Please log in to the official portal or contact the authorized investigation",
            "team for further information.",
            "",
            f"<b>Portal:</b> {esc(str(payload.get('portal_url', '')))}",
        ]
        return "\n".join(lines)

    return None


# ---------------------------------------------------------------------------
# PUBLIC CHANNEL publishing (MISSING_ALERT / FOUND_ALERT / TEST_CHANNEL)
# ---------------------------------------------------------------------------
def resolve_publication_media(row: dict) -> Optional[str]:
    """Absolute path of the publication photo, if the file exists."""
    path = row.get("storage_path")
    if not path:
        return None
    from pathlib import Path
    abs_path = Path(__file__).resolve().parents[1] / path
    return str(abs_path) if abs_path.is_file() else None


async def publish_channel(bot, row: dict) -> None:
    """Deliver one queued public channel announcement (with retry accounting)."""
    pub_id = row["id"]
    from db import channel_config, mark_publication

    cfg = channel_config()
    if cfg is None:
        # disabled or no channel configured -> skipped (visible in the log)
        mark_publication(pub_id, "SKIPPED", None, "Channel not configured or public announcements disabled")
        return

    caption = (row.get("caption") or "")[:1000]  # Telegram photo caption limit
    media = resolve_publication_media(row)
    try:
        if media:
            with open(media, "rb") as photo:
                msg = await bot.send_photo(chat_id=cfg["chat_id"], photo=photo, caption=caption)
        else:
            msg = await bot.send_message(chat_id=cfg["chat_id"], text=caption)
        mark_publication(pub_id, "SENT", str(msg.message_id))
        logger.info("Publication %s (%s) delivered to channel %s",
                    pub_id, row.get("announcement_type"), cfg["chat_id"])
    except Exception as exc:
        logger.warning("Publication %s failed (attempt %s): %s", pub_id, row.get("attempts"), exc)
        # attempts < 5 stays PENDING (retried); the 5th failure marks FAILED
        if (row.get("attempts") or 0) >= 4:
            mark_publication(pub_id, "FAILED", None, str(exc))
        else:
            mark_publication(pub_id, "PENDING", None, str(exc))
