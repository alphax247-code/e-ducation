"""Input parsing for JSON and form payloads."""
import time
from datetime import datetime
from decimal import Decimal, InvalidOperation

from .core.compat import current_app, request

from .errors import ApiError, require


def body():
    data = request.get_json(silent=True) if request.is_json else request.form.to_dict()
    require(isinstance(data, dict), "Send the form data as an object.")
    return data


def text(data, key, label=None, lo=1, hi=200):
    value = data.get(key, "")
    label = label or key.replace("_", " ").capitalize()
    require(isinstance(value, str), f"{label} must be text.")
    value = value.strip()
    require(len(value) >= lo, f"{label} needs at least {lo} character(s).")
    require(len(value) <= hi, f"{label} is limited to {hi} characters.")
    return value


def integer(data, key, label=None, lo=0, hi=10**12):
    label = label or key.replace("_", " ").capitalize()
    try:
        value = int(str(data.get(key, "")).strip())
    except ValueError:
        raise ApiError(f"{label} must be a whole number.") from None
    require(lo <= value <= hi, f"{label} must be between {lo} and {hi}.")
    return value


def cents(data, key, label, lo=1, hi=10**9):
    """Parse a decimal amount such as '2.5' into integer hundredths."""
    try:
        value = Decimal(str(data.get(key, "")).strip()) * 100
        require(value.is_finite() and value == value.to_integral_value(), f"{label} allows two decimals at most.")
    except (InvalidOperation, ValueError):
        raise ApiError(f"{label} must be a number.") from None
    require(lo <= value <= hi, f"{label} must be between {lo / 100:g} and {hi / 100:g}.")
    return int(value)


def when(data, key, label):
    """Accept epoch seconds or an ISO date-time; naive values are in the school's time zone."""
    raw = str(data.get(key, "")).strip()
    try:
        if raw.isdigit():
            return int(raw)
        parsed = datetime.fromisoformat(raw)
    except ValueError:
        raise ApiError(f"{label} is not a valid date and time.") from None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=current_app.config["TIMEZONE"])
    return int(parsed.timestamp())


def now():
    return int(time.time())


def phone(data, key="phone", label="Phone number"):
    """Normalise to +country digits (E.164). Numbers without a country code get the school's default."""
    import re
    raw = str(data.get(key, "")).strip()
    require(raw, f"{label} is required.")
    digits = re.sub(r"[\s().-]", "", raw)
    require(re.fullmatch(r"\+?\d{7,16}|00\d{7,16}", digits), f"{label} must contain only digits, for example +258 84 123 4567.")
    if digits.startswith("00"):
        digits = "+" + digits[2:]
    elif not digits.startswith("+"):
        digits = "+" + current_app.config["DEFAULT_COUNTRY_CODE"] + digits.lstrip("0")
    require(re.fullmatch(r"\+[1-9]\d{7,14}", digits), f"{label} is not a valid number. Include the country code, for example +258 84 123 4567.")
    return digits
