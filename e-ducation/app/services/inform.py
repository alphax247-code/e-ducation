"""Tell people things: an in-app notice, plus email when it matters (reminders, plans)."""
import json
from datetime import datetime

from ..core.compat import current_app

from .. import notify
from ..db import one, run
from ..messages import msg
from ..validate import now


def when_text(timestamp):
    return datetime.fromtimestamp(timestamp, current_app.config["TIMEZONE"]).strftime("%a %d %b, %H:%M")


def tell(user_id, kind, params, link="", email_key=None, sms=False):
    run("INSERT INTO notifications(user_id,kind,params,link,created_at) VALUES (?,?,?,?,?)",
        user_id, kind, json.dumps(params, ensure_ascii=False), link, now())
    if email_key:
        user = one("SELECT email, phone, language FROM users WHERE id=?", user_id)
        text = msg(user["language"], email_key, **{k: str(v) for k, v in params.items()})
        notify.email(user["email"], "e-Ducation", text)
        if sms and current_app.config["SMS_REMINDERS"]:
            notify.sms(user["phone"], text)
