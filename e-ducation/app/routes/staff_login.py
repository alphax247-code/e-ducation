from ..core.compat import Blueprint, current_app, g, jsonify, request
from ..core.compat import check_password_hash, generate_password_hash

from .. import security, staffsec
from ..db import one, run
from ..errors import require
from ..staffsec import any_staff, audit
from ..validate import body, text

bp = Blueprint("staff_login", __name__)
_DUMMY = generate_password_hash("timing-equaliser")


def view(staff):
    return {"id": staff["id"], "name": staff["name"], "email": staff["email"], "department": staff["department"],
            "verified": bool(g.staff_verified), "totp_on": bool(staff["totp_on"])}


@bp.post("/staff/login")
def login():
    data = body()
    email = text(data, "email", hi=200).lower()
    key = f"staff:{request.remote_addr}:{email}"
    security.throttle(key, limit=6)
    staff = one("SELECT * FROM staff WHERE email=? AND active=1", email)
    ok = check_password_hash(staff["password_hash"] if staff else _DUMMY, str(data.get("password", "")))
    if not (staff and ok):
        security.record_failure(key)
        require(False, "Email or password is incorrect.", 401)
    needs_code = current_app.config["STAFF_2FA"]
    if needs_code and staff["totp_on"]:
        if not staffsec.totp_ok(staff["totp_secret"], data.get("code")):
            security.record_failure(key)
            return jsonify(need_code=True, error="Enter the 6-digit code from your authenticator app." if not data.get("code")
                           else "That code is not right."), 401
    verified = (not needs_code) or bool(staff["totp_on"])
    g.staff, g.staff_verified = staff, verified
    resp = staffsec.start(jsonify(view(staff)), staff["id"], verified)
    audit("login")
    return resp


@bp.post("/staff/logout")
def logout():
    return staffsec.finish(jsonify(ok=True))


@bp.get("/staff/me")
def me():
    return jsonify(view(g.staff) if g.staff else None)


@bp.post("/staff/2fa/start")
@any_staff
def two_fa_start():
    require(not g.staff["totp_on"], "Two-step sign-in is already on.", 409)
    secret = staffsec.new_secret()
    run("UPDATE staff SET totp_secret=? WHERE id=?", secret, g.staff["id"])
    uri = f"otpauth://totp/e-Ducation:{g.staff['email']}?secret={secret}&issuer=e-Ducation"
    return jsonify(secret=secret, uri=uri)


@bp.post("/staff/2fa/confirm")
@any_staff
def two_fa_confirm():
    row = one("SELECT * FROM staff WHERE id=?", g.staff["id"])
    require(row["totp_secret"] and staffsec.totp_ok(row["totp_secret"], body().get("code")), "That code is not right.")
    run("UPDATE staff SET totp_on=1 WHERE id=?", row["id"])
    run("UPDATE staff_sessions SET verified=1 WHERE staff_id=?", row["id"])
    g.staff = one("SELECT * FROM staff WHERE id=?", row["id"])
    g.staff_verified = True
    audit("2fa_enabled")
    return jsonify(view(g.staff))


@bp.post("/staff/password")
@any_staff
def password():
    data = body()
    row = one("SELECT * FROM staff WHERE id=?", g.staff["id"])
    require(check_password_hash(row["password_hash"], str(data.get("current", ""))), "Current password is incorrect.", 403)
    run("UPDATE staff SET password_hash=? WHERE id=?", generate_password_hash(text(data, "new", "New password", lo=10, hi=128)), row["id"])
    audit("password_changed")
    return jsonify(ok=True)
