"""FindTrack AI application factory and entry point."""
import atexit
import logging
import os
import threading

if __name__ == "__main__":
    from bootstrap import ensure_runtime

    _bootstrap_exit_code = ensure_runtime()
    if _bootstrap_exit_code is not None:
        raise SystemExit(_bootstrap_exit_code)

from flask import Flask, render_template

from config import BASE_DIR, Config


def create_app():
    app = Flask(__name__)
    app.config.from_object(Config)
    Config.ensure_dirs()

    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s [%(name)s] %(message)s",
        handlers=[logging.StreamHandler(),
                  logging.FileHandler(os.path.join(BASE_DIR, "logs", "findtrack.log"),
                                      encoding="utf-8")])

    # ------------------------------------------------------------------ db
    from database import db
    with app.app_context():
        db.init_db()
        _seed_admin()
        from ai.model_loader import REGISTRY
        REGISTRY.apply_persisted_settings()

    # ------------------------------------------------------------ blueprints
    from modules.auth import bp as auth_bp, csrf_protect, current_user, csrf_token
    from modules.missing_persons import bp as mp_bp
    from modules.public_portal import bp as public_bp
    from modules.sightings import bp as sightings_bp
    from modules.verification import bp as verif_bp
    from modules.camera_manager import bp as cam_bp
    from modules.multi_camera import bp as mon_bp
    from modules.ai_detection import bp as ai_bp
    from modules.dashboard import bp as dash_bp
    from modules.reports import bp as reports_bp
    from modules.admin import bp as admin_bp

    for bp in (dash_bp, auth_bp, mp_bp, sightings_bp, verif_bp, cam_bp, mon_bp,
               ai_bp, reports_bp, admin_bp, public_bp):
        app.register_blueprint(bp)

    # ------------------------------------------------------------- camera mgr
    from camera.manager import CameraManager
    app.extensions["camera_manager"] = CameraManager(app)

    # ------------------------------------------------------------------ hooks
    _start_telegram_bot_thread(app)
    if os.environ.get("FINDTRACK_AI_PRELOAD", "1") != "0":
        preload_timer = threading.Timer(2.0, _preload_ai, args=(app,))
        preload_timer.daemon = True
        preload_timer.start()
    @app.before_request
    def _security():
        csrf_protect()

    @app.teardown_appcontext
    def _close_db(exc):
        db.close_db(exc)

    @app.context_processor
    def _globals():
        return {
            "current_user": current_user,
            "csrf_token": csrf_token,
            "fmt_dt": __import__("modules.utils", fromlist=["fmt_dt"]).fmt_dt,
            "app_name": "FindTrack AI",
        }

    @app.errorhandler(403)
    def forbidden(_e):
        return render_template("errors/403.html"), 403

    @app.errorhandler(404)
    def not_found(_e):
        return render_template("errors/404.html"), 404

    @app.errorhandler(500)
    def server_error(_e):
        return render_template("errors/500.html"), 500

    @app.route("/health")
    def health():
        return {"status": "ok", "app": "FindTrack AI"}

    # delayed camera autostart (after server binds)
    threading.Timer(1.5, _autostart, args=(app,)).start()
    _start_retention_thread(app)

    atexit.register(_shutdown, app)
    return app


def _seed_admin():
    import os
    from werkzeug.security import generate_password_hash
    from database import db
    pw = os.environ.get("FINDTRACK_ADMIN_PASSWORD", "Admin@12345")
    if db.seed_admin(generate_password_hash(pw)):
        logging.getLogger("findtrack").info(
            "Default admin created -> username: admin  password: %s (CHANGE IT)", pw)


def _start_telegram_bot_thread(app):
    def _run():
        with app.app_context():
            try:
                from modules.telegram_bot import poll_telegram_updates
                poll_telegram_updates(app)
            except Exception:
                app.logger.exception("Telegram bot poller stopped")

    thread = threading.Thread(target=_run, daemon=True, name="telegram-bot")
    thread.start()


def _preload_ai(app):
    with app.app_context():
        try:
            from ai.model_loader import REGISTRY
            REGISTRY.get_yolo()
            REGISTRY.get_dino()
            app.logger.info("AI model preload: %s", REGISTRY.status())
        except Exception:
            app.logger.exception("AI model preload failed")


def _autostart(app):
    with app.app_context():
        try:
            n = app.extensions["camera_manager"].autostart_enabled()
            app.logger.info("camera autostart: %d camera(s)", n)
        except Exception:
            app.logger.exception("camera autostart failed")


def _start_retention_thread(app):
    def _loop():
        import time
        while True:
            time.sleep(6 * 3600)
            try:
                with app.app_context():
                    _apply_retention()
            except Exception:
                app.logger.exception("retention cleanup failed")

    threading.Thread(target=_loop, daemon=True, name="retention").start()


def _apply_retention():
    from database import db
    from modules.utils import delete_upload
    days = Config.DETECTION_RETENTION_DAYS
    if days <= 0:
        return
    rows = db.query("SELECT id, crop_path FROM detections WHERE "
                    "created_at < datetime('now', ?)", (f'-{days} days',))
    for r in rows:
        delete_upload(r["crop_path"])
    db.execute("DELETE FROM detections WHERE created_at < datetime('now', ?)",
               (f'-{days} days',))


def _shutdown(app):
    try:
        app.extensions["camera_manager"].shutdown_all()
    except Exception:
        pass


app = create_app()

if __name__ == "__main__":
    app.run(host="0.0.0.0", port=5000, threaded=True, debug=False)
