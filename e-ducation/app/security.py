"""Sessions, access control, CSRF protection and login throttling."""
import hashlib
import secrets
import threading
from functools import wraps

from .core.context import current_app, g, get_request

from .db import one, run
from .errors import ApiError, require
from .validate import now

COOKIE = "edu_session"
SESSION_SECONDS = 14 * 86400
_failures, _lock = {}, threading.Lock()


def _digest(token):
    return hashlib.sha256(token.encode()).hexdigest()


def start_session(response, user_id):
    token = secrets.token_urlsafe(32)
    run("INSERT INTO sessions VALUES (?,?,?)", _digest(token), user_id, now() + SESSION_SECONDS)
    response.set_cookie(COOKIE, token, max_age=SESSION_SECONDS, httponly=True, samesite="Lax",
                        secure=current_app.config["COOKIE_SECURE"])
    return response


def end_session(response):
    request = get_request()
    run("DELETE FROM sessions WHERE token_hash=?", _digest(request.cookies.get(COOKIE, "")))
    response.delete_cookie(COOKIE)
    return response


def load_user():
    request = get_request()
    token = request.cookies.get(COOKIE)
    g.user = token and one(
        "SELECT u.* FROM sessions s JOIN users u ON u.id=s.user_id WHERE s.token_hash=? AND s.expires_at>? AND u.suspended=0",
        _digest(token), now())


def check_csrf():
    request = get_request()
    # A custom header cannot be sent cross-site without a CORS preflight, which we never grant.
    if request.method not in ("GET", "HEAD", "OPTIONS") and request.url.path.startswith("/api/") \
            and not request.url.path.startswith("/api/webhooks/"):   # webhooks carry their own signature
        require(request.headers.get("X-EDU") == "1", "Request blocked: missing app header.", 403)


def login_required(fn):
    @wraps(fn)
    def wrapper(*args, **kwargs):
        require(g.user, "Sign in to continue.", 401)
        return fn(*args, **kwargs)
    return wrapper


def require_subscription(user_id):
    row = one("SELECT teacher_until FROM users WHERE id=?", user_id)
    if not row or row["teacher_until"] <= now():
        raise ApiError("An active teacher subscription is needed. Renew it on the Wallet page.", 402)


def throttle(key, limit=8, window=300):
    with _lock:
        recent = [t for t in _failures.get(key, []) if t > now() - window]
        _failures[key] = recent
        require(len(recent) < limit, "Too many attempts. Wait a few minutes and try again.", 429)


def record_failure(key):
    with _lock:
        _failures.setdefault(key, []).append(now())
