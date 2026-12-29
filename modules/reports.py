"""Reports: database-backed report pages + CSV exports + printable views."""
import csv
import io
from datetime import datetime, timedelta, timezone

from flask import Blueprint, Response, abort, render_template, request

from database import db
from modules.auth import login_required, role_required

bp = Blueprint("reports", __name__, url_prefix="/reports")


def _range():
    days = int(request.args.get("days") or 30)
    days = max(1, min(days, 365))
    since = (datetime.now(timezone.utc) - timedelta(days=days)).strftime("%Y-%m-%d")
    return days, since


def _csv_response(filename, header, rows):
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(header)
    w.writerows(rows)
    return Response(buf.getvalue(), mimetype="text/csv",
                    headers={"Content-Disposition": f"attachment; filename={filename}"})


@bp.route("/")
@login_required
def index():
    return render_template("reports/index.html")


@bp.route("/missing-persons")
@login_required
def missing_persons():
    rows = db.query(
        "SELECT mp.*, u.full_name AS officer_name, "
        "(SELECT COUNT(*) FROM missing_person_images i WHERE i.missing_person_id=mp.id) AS images "
        "FROM missing_persons mp LEFT JOIN users u ON u.id=mp.assigned_officer "
        "ORDER BY mp.created_at DESC")
    if request.args.get("format") == "csv":
        return _csv_response("missing_persons.csv",
                             ["case_code", "full_name", "age", "gender", "status",
                              "last_seen_date", "last_seen_location", "officer", "images",
                              "created_at"],
                             [[r["case_code"], r["full_name"], r["age"] or "", r["gender"] or "",
                               r["status"], r["last_seen_date"], r["last_seen_location"],
                               r["officer_name"] or "", r["images"], r["created_at"]] for r in rows])
    return render_template("reports/missing_persons.html", rows=rows)


@bp.route("/detections")
@login_required
def detections():
    days, since = _range()
    rows = db.query(
        "SELECT d.id, d.created_at, d.similarity_score, d.detection_confidence, d.status, "
        "c.name AS camera_name, c.location, mp.case_code, mp.full_name "
        "FROM detections d JOIN cameras c ON c.id=d.camera_id "
        "JOIN missing_persons mp ON mp.id=d.missing_person_id "
        "WHERE substr(d.created_at,1,10)>=? ORDER BY d.created_at DESC", (since,))
    if request.args.get("format") == "csv":
        return _csv_response("detections.csv",
                             ["id", "created_at", "camera", "location", "case", "person",
                              "similarity", "yolo_confidence", "status"],
                             [[r["id"], r["created_at"], r["camera_name"], r["location"],
                               r["case_code"], r["full_name"], f'{r["similarity_score"]:.3f}',
                               f'{r["detection_confidence"]:.3f}', r["status"]] for r in rows])
    daily = db.query(
        "SELECT substr(created_at,1,10) AS day, COUNT(*) AS n FROM detections "
        "WHERE substr(created_at,1,10)>=? GROUP BY day ORDER BY day", (since,))
    per_cam = db.query(
        "SELECT c.name, COUNT(d.id) AS n FROM cameras c LEFT JOIN detections d "
        "ON d.camera_id=c.id AND substr(d.created_at,1,10)>=? GROUP BY c.id ORDER BY n DESC",
        (since,))
    return render_template("reports/detections.html", rows=rows[:400], daily=daily,
                           per_cam=per_cam, days=days)


@bp.route("/sightings")
@login_required
def sightings():
    days, since = _range()
    rows = db.query(
        "SELECT s.*, mp.case_code, u.full_name AS reviewer FROM sightings s "
        "LEFT JOIN missing_persons mp ON mp.id=s.missing_person_id "
        "LEFT JOIN users u ON u.id=s.reviewed_by "
        "WHERE substr(s.created_at,1,10)>=? ORDER BY s.created_at DESC", (since,))
    if request.args.get("format") == "csv":
        return _csv_response("sightings.csv",
                             ["ticket", "created_at", "location", "seen_at", "case",
                              "status", "reviewer", "remarks"],
                             [[r["ticket_code"], r["created_at"], r["location"], r["seen_at"],
                               r["case_code"] or "", r["status"], r["reviewer"] or "",
                               r["review_remarks"]] for r in rows])
    monthly = db.query(
        "SELECT substr(created_at,1,7) AS month, COUNT(*) AS n FROM sightings "
        "GROUP BY month ORDER BY month DESC LIMIT 12")
    return render_template("reports/sightings.html", rows=rows[:400], monthly=monthly, days=days)


@bp.route("/verification")
@login_required
def verification():
    rows = db.query(
        "SELECT v.*, us.full_name AS by_name FROM verification_records v "
        "LEFT JOIN users us ON us.id=v.decided_by ORDER BY v.created_at DESC LIMIT 500")
    if request.args.get("format") == "csv":
        return _csv_response("verification_history.csv",
                             ["created_at", "target_type", "target_id", "decision",
                              "previous_status", "decided_by", "remarks"],
                             [[r["created_at"], r["target_type"], r["target_id"], r["decision"],
                               r["previous_status"], r["by_name"] or "", r["remarks"]] for r in rows])
    return render_template("reports/verification.html", rows=rows)


@bp.route("/cameras")
@login_required
def cameras():
    rows = db.query(
        "SELECT c.id, c.name, c.camera_type, c.location, "
        "(SELECT MAX(created_at) FROM camera_status_logs l WHERE l.camera_id=c.id "
        " AND l.event_type='online') AS last_online, "
        "(SELECT COUNT(*) FROM camera_status_logs l WHERE l.camera_id=c.id "
        " AND l.event_type='error') AS errors, "
        "(SELECT COUNT(*) FROM detections d WHERE d.camera_id=c.id) AS detections "
        "FROM cameras c ORDER BY c.id")
    logs = db.query("SELECT l.*, c.name AS camera_name FROM camera_status_logs l "
                    "JOIN cameras c ON c.id=l.camera_id ORDER BY l.id DESC LIMIT 200")
    if request.args.get("format") == "csv":
        return _csv_response("camera_uptime.csv",
                             ["id", "name", "type", "location", "last_online", "errors",
                              "detections"],
                             [[r["id"], r["name"], r["camera_type"], r["location"],
                               r["last_online"] or "", r["errors"], r["detections"]] for r in rows])
    return render_template("reports/cameras.html", rows=rows, logs=logs)


@bp.route("/notifications")
@login_required
def notifications():
    rows = db.query("SELECT * FROM notification_logs ORDER BY id DESC LIMIT 400")
    if request.args.get("format") == "csv":
        return _csv_response("telegram_notifications.csv",
                             ["created_at", "chat_id", "status", "message", "error"],
                             [[r["created_at"], r["target_chat_id"], r["status"],
                               r["message_text"][:200], r["error_text"]] for r in rows])
    return render_template("reports/notifications.html", rows=rows)
