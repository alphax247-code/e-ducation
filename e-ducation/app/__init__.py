"""Application package."""
import logging
import os
import sqlite3
import time

STATIC = os.path.join(os.path.dirname(__file__), "..", "static")
CSP = ("default-src 'self'; media-src 'self' blob:; img-src 'self' data: blob:; "
       "worker-src 'self' blob:; object-src 'none'; base-uri 'none'; frame-ancestors 'none'")


def create_app(overrides=None):
    from .core.compat import Flask, jsonify, request, send_from_directory
    from werkzeug.exceptions import HTTPException

    from . import config, db, jobs, security, staffsec
    from .errors import ApiError
    from .routes import (assessments, auth, classroom, courses, help, lessons, library, notifications, plans, forum, announce, chat, staff_forum, recordings, wallet,
                         staff_board, staff_rights, staff_schools, schools, school_records, guardians, privacy, staff_login, staff_manage, staff_support, staff_tech)

    app = Flask(__name__, static_folder=None)
    app.config.update(config.load())
    app.config.update(overrides or {})
    app.json.sort_keys = False  # keep indicator groups in the order they are written
    db.init(app.config["DATA_DIR"])
    app.teardown_appcontext(db.close)
    app.before_request(security.check_csrf)
    app.before_request(security.load_user)
    app.before_request(staffsec.load)
    for module in (auth, wallet, courses, lessons, plans, notifications, forum, announce, chat, staff_forum, classroom, recordings, assessments, library, help,
                   staff_login, staff_manage, staff_support, staff_tech, staff_board, staff_rights, staff_schools, schools, school_records, guardians, privacy):
        app.register_blueprint(module.bp, url_prefix="/api")

    @app.errorhandler(ApiError)
    def api_error(exc):
        return jsonify(error=exc.message), exc.status

    @app.errorhandler(sqlite3.IntegrityError)
    def conflict(_exc):
        return jsonify(error="That has already been done."), 409

    @app.errorhandler(HTTPException)
    def http_error(exc):
        message = "That file is too large." if exc.code == 413 else exc.description
        return jsonify(error=message), exc.code

    @app.after_request
    def headers(response):
        response.headers.setdefault("Content-Security-Policy", CSP)
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Referrer-Policy"] = "same-origin"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Permissions-Policy"] = "camera=(self), microphone=(self), geolocation=()"
        if request.is_secure or request.headers.get("X-Forwarded-Proto") == "https":
            response.headers["Strict-Transport-Security"] = "max-age=31536000"
        return response

    @app.errorhandler(Exception)
    def crash(exc):
        if isinstance(exc, HTTPException):
            return http_error(exc)
        logging.exception("unhandled error")
        try:
            conn = db.connect(app.config["DATA_DIR"])
            conn.execute("INSERT INTO error_log(path,message,created_at) VALUES (?,?,?)",
                         (request.path, f"{type(exc).__name__}: {exc}"[:500], int(time.time())))
            conn.close()
        except Exception:
            pass
        return jsonify(error="Something went wrong on our side. It has been reported."), 500

    @app.get("/staff")
    def staff_page():
        return send_from_directory(STATIC, "staff.html")

    @app.get("/")
    def index():
        return send_from_directory(STATIC, "index.html")

    @app.get("/sw.js")
    def service_worker():          # must live at the root to control the whole site
        r = send_from_directory(STATIC, "sw.js", mimetype="text/javascript")
        r.headers["Cache-Control"] = "no-cache"
        return r

    @app.get("/manifest.webmanifest")
    def manifest():
        return send_from_directory(STATIC, "manifest.webmanifest", mimetype="application/manifest+json")

    @app.get("/static/<path:name>")
    def static_files(name):
        return send_from_directory(STATIC, name)

    if app.config["RUN_JOBS"]:
        jobs.start(app)
    return app
