"""Sign-up, sign-in and password recovery. Email AND phone are required in every step."""
from ..core.compat import Blueprint, current_app, g, jsonify, request
from ..core.compat import check_password_hash, generate_password_hash

from .. import notify, security
from ..db import many, one, run
from ..errors import ApiError, require
from ..messages import msg
from ..services import ledger, limits, otp
from ..validate import body, now, phone, text

bp = Blueprint("auth", __name__)
_DUMMY = generate_password_hash("timing-equaliser")
BAD = "Email, phone number or password is incorrect."


def profile(user):
    cfg = current_app.config
    uid = user["id"]
    return {
        "id": uid, "name": user["name"], "email": user["email"], "phone": user["phone"], "language": user["language"],
        "teacher_until": user["teacher_until"], "teaching": user["teacher_until"] > now(),
        "wallet": ledger.balance(ledger.wallet(uid)), "held": ledger.balance(ledger.held(uid)),
        "earnings": ledger.balance(ledger.earnings(uid)),
        "today": len(limits.classes_on(uid, now())), "daily_limit": cfg["MAX_CLASSES_PER_DAY"],
        "unread": one("SELECT COUNT(*) AS n FROM notifications WHERE user_id=? AND read_at IS NULL", uid)["n"],
    }


@bp.get("/config")
def public_config():
    cfg = current_app.config
    return jsonify(categories=cfg["CATEGORIES"], credit_price=cfg["CREDIT_PRICE_MZN_CENTS"],
                   subscription_price=cfg["SUBSCRIPTION_MZN_CENTS"], payments_mode=cfg["PAYMENTS_MODE"],
                   payment_instructions=cfg["PAYMENT_INSTRUCTIONS"], teacher_share=cfg["TEACHER_SHARE_PERCENT"],
                   billable_percent=cfg["BILLABLE_ATTENDANCE_PERCENT"], pass_percent=cfg["SCHOOL_PASS_PERCENT"], timezone=str(cfg["TIMEZONE"]),
                   languages=cfg["LANGUAGES"], country_code=cfg["DEFAULT_COUNTRY_CODE"],
                   login_requires_both=cfg["LOGIN_REQUIRES_BOTH"], library_fee=cfg["LIBRARY_PLATFORM_PERCENT"], max_classes=cfg["MAX_CLASSES_PER_DAY"],
                   staff_online=bool(one("SELECT 1 FROM staff WHERE department='support' AND active=1 AND last_seen>?", now() - 90)))


def _language(data):
    lang = data.get("language", "en")
    return lang if lang in current_app.config["LANGUAGES"] else "en"


def _send_both(user, purpose, force=False):
    for channel in ("email", "phone"):
        otp.send(user, purpose, channel, force)


def _account(data, purpose_hint=""):
    """The account whose email AND phone both match what was typed, or None."""
    email = text(data, "email", lo=5, hi=200).lower()
    number = phone(data)
    return one("SELECT * FROM users WHERE email=? AND phone=?", email, number), email, number


@bp.post("/register")
def register():
    data = body()
    email = text(data, "email", lo=5, hi=200).lower()
    require("@" in email and "." in email.split("@")[-1], "Enter a valid email address.")
    number = phone(data)
    name = text(data, "name", "Full name", lo=2, hi=80)
    password = text(data, "password", lo=8, hi=128)
    require(data.get("accept") in ("yes", True), "Accept the terms to create an account.")
    security.throttle(f"reg:{request.remote_addr}", limit=30, window=3600)
    security.record_failure(f"reg:{request.remote_addr}")
    by_email, by_phone = one("SELECT * FROM users WHERE email=?", email), one("SELECT * FROM users WHERE phone=?", number)
    for found, what in ((by_email, "email address"), (by_phone, "phone number")):
        require(not found or not (found["email_verified"] and found["phone_verified"]),
                f"That {what} already has an account. Sign in or recover your password.", 409)
    # An account that was never verified can be claimed again by whoever proves they hold both contacts.
    require(not (by_email and by_phone and by_email["id"] != by_phone["id"]), "That email or phone number is already being registered.", 409)
    existing = by_email or by_phone
    lang = _language(data)
    if existing:
        run("UPDATE users SET name=?, email=?, phone=?, password_hash=?, language=? WHERE id=?", name, email, number,
            generate_password_hash(password), lang, existing["id"])
        uid = existing["id"]
    else:
        uid = run("INSERT INTO users(email,phone,name,password_hash,language,created_at) VALUES (?,?,?,?,?,?)",
                  email, number, name, generate_password_hash(password), lang, now()).lastrowid
    _send_both(one("SELECT * FROM users WHERE id=?", uid), "signup", force=True)
    return jsonify(pending=True, email=email, phone=number), 201


@bp.post("/register/verify")
def verify():
    data = body()
    user, email, number = _account(data)
    key = f"verify:{request.remote_addr}:{email}"
    security.throttle(key, limit=10)
    ok = bool(user) and otp.check_both(user["id"], "signup", data.get("email_code"), data.get("phone_code"))
    if not ok:
        security.record_failure(key)
        require(False, "One of the codes is wrong or has expired. Check both, or ask for new codes.", 400)
    run("UPDATE users SET email_verified=1, phone_verified=1 WHERE id=?", user["id"])
    return security.start_session(jsonify(profile(one("SELECT * FROM users WHERE id=?", user["id"]))), user["id"])


@bp.post("/register/resend")
def resend():
    data = body()
    user, email, _ = _account(data)
    require(data.get("channel") in ("email", "phone"), "Choose email or phone.")
    security.throttle(f"resend:{request.remote_addr}", limit=20, window=3600)
    security.record_failure(f"resend:{request.remote_addr}")
    if user and not (user["email_verified"] and user["phone_verified"]):
        otp.send(user, data.get("purpose") if data.get("purpose") == "recover" else "signup", data["channel"])
    return jsonify(ok=True)  # the same answer whether or not an account matched


@bp.post("/login")
def login():
    data = body()
    email = text(data, "email", hi=200).lower()
    cfg = current_app.config
    number = phone(data) if cfg["LOGIN_REQUIRES_BOTH"] or data.get("phone") else None
    key = f"{request.remote_addr}:{email}"
    security.throttle(key)
    user = one("SELECT * FROM users WHERE email=?", email)
    match = user and (number is None or user["phone"] == number)
    ok = check_password_hash(user["password_hash"] if user else _DUMMY, str(data.get("password", "")))
    if not (match and ok):
        security.record_failure(key)
        require(False, BAD, 401)
    if not (user["email_verified"] and user["phone_verified"]):
        raise ApiError("Verify your email and phone number first. We can send new codes.", 403)
    require(not user["suspended"], "This account is suspended. Contact support to resolve it.", 403)
    return security.start_session(jsonify(profile(user)), user["id"])


@bp.post("/logout")
def logout():
    return security.end_session(jsonify(ok=True))


@bp.get("/me")
def me():
    return jsonify(profile(g.user) if g.user else None)


@bp.post("/me/language")
@security.login_required
def set_language():
    lang = body().get("language")
    require(lang in current_app.config["LANGUAGES"], "Choose one of the listed languages.")
    run("UPDATE users SET language=? WHERE id=?", lang, g.user["id"])
    return jsonify(ok=True)


@bp.post("/recover/start")
def recover_start():
    data = body()
    user, email, _ = _account(data)
    key = f"recover:{request.remote_addr}"
    security.throttle(key, limit=10, window=3600)
    security.record_failure(key)
    if user and user["email_verified"] and user["phone_verified"] and not user["suspended"]:
        try:
            _send_both(user, "recover")
        except ApiError:
            pass  # cooldown or hourly cap: do not reveal anything
    return jsonify(ok=True)  # identical whether or not email and phone matched one account


@bp.post("/recover/finish")
def recover_finish():
    data = body()
    user, email, _ = _account(data)
    password = text(data, "new_password", "New password", lo=8, hi=128)
    key = f"recfin:{request.remote_addr}:{email}"
    security.throttle(key, limit=10)
    ok = bool(user) and otp.check_both(user["id"], "recover", data.get("email_code"), data.get("phone_code"))
    if not ok:
        security.record_failure(key)
        require(False, "One of the codes is wrong or has expired. Check both, or ask for new codes.", 400)
    run("UPDATE users SET password_hash=? WHERE id=?", generate_password_hash(password), user["id"])
    run("DELETE FROM sessions WHERE user_id=?", user["id"])
    lang = user["language"]
    notify.email(user["email"], msg(lang, "subject_code"), msg(lang, "pw_changed"))
    notify.sms(user["phone"], msg(lang, "pw_changed"))
    return jsonify(ok=True)
