"""One-time codes sent to both the email address and the phone number."""
import hashlib
import hmac
import os
import secrets

from ..core.compat import current_app

from .. import notify
from ..db import one, run
from ..errors import require
from ..messages import msg
from ..validate import now

MAX_TRIES = 5
HOURLY_LIMIT = 6


def _secret():
    path = os.path.join(current_app.config["DATA_DIR"], "secret.key")
    if not os.path.exists(path):
        with open(path, "w") as fh:
            fh.write(secrets.token_hex(32))
        os.chmod(path, 0o600)
    with open(path) as fh:
        return fh.read().encode()


def _hash(user_id, purpose, channel, code):
    return hmac.new(_secret(), f"{user_id}:{purpose}:{channel}:{code}".encode(), hashlib.sha256).hexdigest()


def send(user, purpose, channel, force=False):
    """Create and deliver a fresh code. Respects a resend cooldown and an hourly cap."""
    cfg = current_app.config
    last = one("SELECT created_at FROM otp_codes WHERE user_id=? AND purpose=? AND channel=? ORDER BY id DESC LIMIT 1",
               user["id"], purpose, channel)
    if last and not force:
        wait = cfg["OTP_RESEND_SECONDS"] - (now() - last["created_at"])
        require(wait <= 0, f"Wait {wait} seconds before asking for another code.", 429)
    sent = one("SELECT COUNT(*) AS n FROM otp_codes WHERE user_id=? AND channel=? AND created_at>?", user["id"], channel, now() - 3600)["n"]
    require(sent < HOURLY_LIMIT, "Too many codes requested. Try again in an hour.", 429)
    run("UPDATE otp_codes SET used=1 WHERE user_id=? AND purpose=? AND channel=?", user["id"], purpose, channel)
    code = f"{secrets.randbelow(10**6):06d}"
    run("INSERT INTO otp_codes(user_id,purpose,channel,code_hash,expires_at,created_at) VALUES (?,?,?,?,?,?)",
        user["id"], purpose, channel, _hash(user["id"], purpose, channel, code), now() + cfg["OTP_TTL_SECONDS"], now())
    lang = user.get("language") or "en"
    kind = "code_recover" if purpose == "recover" else "code_signup"
    text = msg(lang, kind, code=code, minutes=cfg["OTP_TTL_SECONDS"] // 60, what=msg(lang, channel))
    if channel == "email":
        notify.email(user["email"], msg(lang, "subject_code"), text)
    else:
        notify.sms(user["phone"], text)


def _live(user_id, purpose, channel):
    row = one("SELECT * FROM otp_codes WHERE user_id=? AND purpose=? AND channel=? AND used=0 ORDER BY id DESC LIMIT 1",
              user_id, purpose, channel)
    return row if row and row["expires_at"] >= now() and row["attempts"] < MAX_TRIES else None


def check_both(user_id, purpose, email_code, phone_code):
    """True only if BOTH codes are right. Nothing is used up unless both are; each wrong code costs a try."""
    rows = {ch: _live(user_id, purpose, ch) for ch in ("email", "phone")}
    given = {"email": email_code, "phone": phone_code}
    good = {ch: bool(rows[ch]) and hmac.compare_digest(rows[ch]["code_hash"], _hash(user_id, purpose, ch, str(given[ch] or "").strip()))
            for ch in rows}
    if all(good.values()):
        for ch in rows:
            run("UPDATE otp_codes SET used=1 WHERE id=?", rows[ch]["id"])
        return True
    for ch in rows:
        if rows[ch] and not good[ch]:
            run("UPDATE otp_codes SET attempts=attempts+1 WHERE id=?", rows[ch]["id"])
    return False
