"""Delivery of email and SMS. Real delivery needs SMTP settings and an SMS gateway with an HTTP API.

Without them, messages are written to the server log (development only) so you can still test sign-up.
"""
import json
import logging
import smtplib
import threading
import urllib.request
from email.message import EmailMessage

from .core.compat import current_app

SENT = []  # filled only when NOTIFY_CAPTURE is on (tests)
log = logging.getLogger("notify")


def status(cfg=None):
    cfg = cfg or current_app.config
    return {"email": bool(cfg["SMTP_HOST"]), "sms": bool(cfg["SMS_WEBHOOK_URL"])}


def _smtp(cfg, to, subject, body):
    msg = EmailMessage()
    msg["From"], msg["To"], msg["Subject"] = cfg["SMTP_FROM"], to, subject
    msg.set_content(body)
    with smtplib.SMTP(cfg["SMTP_HOST"], cfg["SMTP_PORT"], timeout=15) as server:
        server.starttls()
        if cfg["SMTP_USER"]:
            server.login(cfg["SMTP_USER"], cfg["SMTP_PASSWORD"])
        server.send_message(msg)


def _sms(cfg, to, text):
    """POST {"to": "+258...", "text": "..."} with a bearer token. Adapt to your gateway if it differs."""
    req = urllib.request.Request(cfg["SMS_WEBHOOK_URL"], data=json.dumps({"to": to, "text": text}).encode(),
                                 headers={"Content-Type": "application/json", "Authorization": "Bearer " + cfg["SMS_WEBHOOK_TOKEN"]})
    urllib.request.urlopen(req, timeout=15).read()


def _dispatch(channel, to, subject, body):
    cfg = dict(current_app.config)
    if cfg["NOTIFY_CAPTURE"]:
        SENT.append({"channel": channel, "to": to, "subject": subject, "body": body})
        return
    send, ready = (_smtp, cfg["SMTP_HOST"]) if channel == "email" else (_sms, cfg["SMS_WEBHOOK_URL"])
    if not ready:
        log.warning("[not delivered, %s not configured] to=%s subject=%s body=%s", channel, to, subject, body)
        return

    def work():
        try:
            send(cfg, to, subject, body) if channel == "email" else send(cfg, to, body)
        except Exception:
            log.exception("delivery failed (%s to %s)", channel, to)
    threading.Thread(target=work, daemon=True).start()


def email(to, subject, body):
    _dispatch("email", to, subject, body)


def sms(to, text):
    _dispatch("phone", to, "", text)
