"""Staff accounts: separate from users, department permissions, audit trail, 2-step login (TOTP)."""
import base64
import hashlib
import hmac
import secrets
import struct
import time
from functools import wraps

from .core.context import current_app, g, get_request

from .db import one, run
from .errors import require
from .validate import now

COOKIE = "edu_staff"
SESSION_SECONDS = 12 * 3600
DEPARTMENTS = ("board", "management", "tech", "support")


def _digest(token):
    return hashlib.sha256(token.encode()).hexdigest()


def hotp(secret, counter):
    key = base64.b32decode(secret)
    mac = hmac.new(key, struct.pack(">Q", counter), hashlib.sha1).digest()
    offset = mac[-1] & 15
    return f"{(struct.unpack('>I', mac[offset:offset + 4])[0] & 0x7FFFFFFF) % 10**6:06d}"


def totp_ok(secret, code):
    code = str(code or "").strip().replace(" ", "")
    step = int(time.time()) // 30
    return any(hmac.compare_digest(hotp(secret, step + drift), code) for drift in (-1, 0, 1))


def new_secret():
    return base64.b32encode(secrets.token_bytes(10)).decode()


def start(response, staff_id, verified):
    token = secrets.token_urlsafe(32)
    run("INSERT INTO staff_sessions VALUES (?,?,?,?)", _digest(token), staff_id, int(verified), now() + SESSION_SECONDS)
    response.set_cookie(COOKIE, token, max_age=SESSION_SECONDS, httponly=True, samesite="Strict",
                        secure=current_app.config["COOKIE_SECURE"], path="/api/staff")
    return response


def finish(response):
    request = get_request()
    run("DELETE FROM staff_sessions WHERE token_hash=?", _digest(request.cookies.get(COOKIE, "")))
    response.delete_cookie(COOKIE, path="/api/staff")
    return response


def load():
    request = get_request()
    g.staff = g.staff_verified = None
    token = request.cookies.get(COOKIE)
    if not token or not request.url.path.startswith("/api/staff"):
        return
    row = one("""SELECT s.*, t.verified FROM staff_sessions t JOIN staff s ON s.id=t.staff_id
                 WHERE t.token_hash=? AND t.expires_at>? AND s.active=1""", _digest(token), now())
    if row:
        g.staff, g.staff_verified = row, bool(row["verified"])


def audit(action, target="", detail=""):
    staff = g.get("staff")
    run("INSERT INTO audit_log(staff_id,actor,action,target,detail,created_at) VALUES (?,?,?,?,?,?)",
        staff["id"] if staff else None, f"{staff['name']} ({staff['department']})" if staff else "system",
        action, str(target), str(detail)[:500], now())


def staff_required(*departments, write=True):
    """Board members can read everything but only change what is listed for 'board' explicitly."""
    def decorator(fn):
        @wraps(fn)
        def wrapper(*args, **kwargs):
            require(g.staff, "Sign in to the staff console.", 401)
            require(g.staff_verified, "Finish two-step setup first.", 401)
            dept = g.staff["department"]
            allowed = set(departments)
            if not write:
                allowed.add("board")  # read access for the Board
            require(not departments or dept in allowed, "Your department cannot do that.", 403)
            return fn(*args, **kwargs)
        return wrapper
    return decorator


def any_staff(fn):
    """Signed in, 2-step not necessarily complete (used only by the setup endpoints)."""
    @wraps(fn)
    def wrapper(*args, **kwargs):
        require(g.staff, "Sign in to the staff console.", 401)
        return fn(*args, **kwargs)
    return wrapper
