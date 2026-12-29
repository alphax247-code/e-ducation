"""All tunable business rules and settings. Override any of them with environment variables."""
import os
from zoneinfo import ZoneInfo


def _read_env_file():
    """Settings saved by the installer live in .env next to the app. Real environment variables win."""
    path = os.path.join(os.path.dirname(__file__), "..", ".env")
    try:
        lines = open(path, encoding="utf-8").read().splitlines()
    except OSError:
        return
    for line in lines:
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            key, value = line.split("=", 1)
            os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


_read_env_file()


def _tiers(raw):
    """'Name:max students:monthly price in MZN cents,...' sorted by size. The defaults are placeholders: set your own prices."""
    out = []
    for part in raw.split(","):
        name, size, price = part.strip().split(":")
        out.append({"id": name.strip().lower(), "name": name.strip(), "max": int(size), "mzn_cents": int(price)})
    return sorted(out, key=lambda t: t["max"])


def _int(name, default):
    return int(os.getenv(name, default))


def load():
    base = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
    data = os.getenv("DATA_DIR", os.path.join(base, "data"))
    return {
        "DATA_DIR": data,
        "TIMEZONE": ZoneInfo(os.getenv("TIMEZONE", "Africa/Maputo")),
        # Money. Credits and MZN are both stored as integer hundredths.
        "CREDIT_PRICE_MZN_CENTS": _int("CREDIT_PRICE_MZN_CENTS", 1000),   # 1 credit = 10 MZN
        "SUBSCRIPTION_MZN_CENTS": _int("SUBSCRIPTION_MZN_CENTS", 50000),  # 500 MZN / 30 days
        "SUBSCRIPTION_DAYS": 30,
        "TEACHER_SHARE_PERCENT": 90,
        "MIN_PAYOUT_CENTS": _int("MIN_PAYOUT_CENTS", 1000),
        # Classes
        "MAX_CLASSES_PER_DAY": 5,
        "BILLABLE_ATTENDANCE_PERCENT": _int("BILLABLE_ATTENDANCE_PERCENT", 50),
        "JOIN_EARLY_SECONDS": 600,
        "AUTO_END_GRACE_SECONDS": 1800,
        "MAX_ROOM_STUDENTS": _int("MAX_ROOM_STUDENTS", 20),
        # Payments: "sandbox" confirms instantly (development only); "manual" waits for an admin.
        "PAYMENTS_MODE": os.getenv("PAYMENTS_MODE", "manual"),   # sandbox | manual | gateway | mpesa
        "GATEWAY_URL": os.getenv("GATEWAY_URL", ""), "GATEWAY_KEY": os.getenv("GATEWAY_KEY", ""),
        "MPESA_BASE_URL": os.getenv("MPESA_BASE_URL", "https://api.sandbox.vm.co.mz:18352"), "MPESA_API_KEY": os.getenv("MPESA_API_KEY", ""),
        "MPESA_PUBLIC_KEY": os.getenv("MPESA_PUBLIC_KEY", ""), "MPESA_SERVICE_PROVIDER_CODE": os.getenv("MPESA_SERVICE_PROVIDER_CODE", ""),
        "MPESA_ORIGIN": os.getenv("MPESA_ORIGIN", "developer.mpesa.vm.co.mz"), "MPESA_TIMEOUT": _int("MPESA_TIMEOUT", 90),
        "GATEWAY_WEBHOOK_SECRET": os.getenv("GATEWAY_WEBHOOK_SECRET", ""), "PUBLIC_URL": os.getenv("PUBLIC_URL", ""),
        "GATEWAY_PAYOUTS": _int("GATEWAY_PAYOUTS", 0),            # 1: send withdrawals through the gateway
        "PAYMENT_EXPIRY_MINUTES": _int("PAYMENT_EXPIRY_MINUTES", 30),
        "PAYOUT_HOLD_DAYS": _int("PAYOUT_HOLD_DAYS", 3),          # new earnings wait this long before they can be withdrawn
        "PAYOUT_AUTO_MAX_CENTS": _int("PAYOUT_AUTO_MAX_CENTS", 0),  # gateway payouts up to this size skip staff approval (0 = never)
        "LIBRARY_PLATFORM_PERCENT": _int("LIBRARY_PLATFORM_PERCENT", 10),
        "LIBRARY_MAX_PRICE_CENTS": _int("LIBRARY_MAX_PRICE_CENTS", 50_000),
        "LIBRARY_TRANSLATION_HOLDER_PERCENT": _int("LIBRARY_TRANSLATION_HOLDER_PERCENT", 50),
        "SCHOOL_TIERS": _tiers(os.getenv("SCHOOL_TIERS", "Small:100:150000,Medium:300:350000,Large:1000:900000,Campus:3000:2000000,Network:10000:5000000")),
        "SCHOOL_TRIAL_DAYS": _int("SCHOOL_TRIAL_DAYS", 30), "SCHOOL_GRACE_DAYS": _int("SCHOOL_GRACE_DAYS", 7),
        "BACKUP_DIR": os.getenv("BACKUP_DIR", os.path.join(data, "backups")),
        "BACKUP_KEEP": _int("BACKUP_KEEP", 14),            # newest backups kept
        "BACKUP_HOURS": _int("BACKUP_HOURS", 24),          # 0 turns scheduled backups off
        "SCHOOL_PASS_PERCENT": _int("SCHOOL_PASS_PERCENT", 50),   # final average that counts as passing in school reports
        "SCHOOL_ATTENDANCE_ALERT": _int("SCHOOL_ATTENDANCE_ALERT", 70),   # attendance percent below which a student is flagged
        "LIBRARY_AUTO_APPROVE_AFTER": _int("LIBRARY_AUTO_APPROVE_AFTER", 3),  # approved priced works after which new prices skip review
        "PAYMENT_INSTRUCTIONS": os.getenv(
            "PAYMENT_INSTRUCTIONS",
            "Send the amount by M-Pesa or e-Mola to the school's number, then enter the transaction ID."),
        "LANGUAGES": ["en", "pt", "es", "fr", "ar", "zh", "sw"],
        "DEFAULT_COUNTRY_CODE": os.getenv("DEFAULT_COUNTRY_CODE", "258"),
        "LOGIN_REQUIRES_BOTH": os.getenv("LOGIN_REQUIRES_BOTH", "1") == "1",
        "OTP_TTL_SECONDS": 600, "OTP_RESEND_SECONDS": 60,
        "NOTIFY_CAPTURE": False,
        "SMTP_HOST": os.getenv("SMTP_HOST", ""), "SMTP_PORT": _int("SMTP_PORT", 587),
        "SMTP_USER": os.getenv("SMTP_USER", ""), "SMTP_PASSWORD": os.getenv("SMTP_PASSWORD", ""),
        "SMTP_FROM": os.getenv("SMTP_FROM", "e-Ducation <no-reply@localhost>"),
        "SMS_WEBHOOK_URL": os.getenv("SMS_WEBHOOK_URL", ""), "SMS_WEBHOOK_TOKEN": os.getenv("SMS_WEBHOOK_TOKEN", ""),
        "SMS_REMINDERS": os.getenv("SMS_REMINDERS", "0") == "1",
        "STAFF_2FA": os.getenv("STAFF_2FA", "1") == "1",
        "SLA_FIRST_RESPONSE_HOURS": _int("SLA_FIRST_RESPONSE_HOURS", 4),
        "SLA_RESOLUTION_HOURS": _int("SLA_RESOLUTION_HOURS", 48),
        "REFUND_WINDOW_DAYS": _int("REFUND_WINDOW_DAYS", 14),
        "APP_NAME": "e-Ducation",
        "COOKIE_SECURE": os.getenv("COOKIE_SECURE", "0") == "1",
        "MAX_CONTENT_LENGTH": _int("MAX_UPLOAD_MB", 100) * 1024 * 1024,
        # WebRTC. TURN is needed on most mobile networks.
        "STUN_URL": os.getenv("STUN_URL", "stun:stun.l.google.com:19302"),
        "TURN_URL": os.getenv("TURN_URL", ""),
        "TURN_SECRET": os.getenv("TURN_SECRET", ""),
        "CATEGORIES": ["Arts", "Business", "Health", "Humanities", "Languages",
                       "Mathematics", "Sciences", "Technology", "Trades", "Other"],
        "RUN_JOBS": os.getenv("RUN_JOBS", "1") == "1",
    }
