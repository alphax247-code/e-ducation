"""The daily class limit and clash detection. Teaching and attending both count."""
from datetime import datetime, timedelta

from ..core.compat import current_app

from ..db import many
from ..errors import require

# A person's classes: lessons they teach plus lessons they hold a seat in.
_MINE = """
 SELECT l.id, l.starts_at, l.duration_min FROM lessons l
  WHERE l.status != 'cancelled' AND (l.teacher_id = ?
    OR EXISTS (SELECT 1 FROM bookings b WHERE b.lesson_id = l.id AND b.user_id = ? AND b.status != 'cancelled'))
    AND l.starts_at >= ? AND l.starts_at < ? AND l.id != ?
"""


def day_bounds(timestamp):
    zone = current_app.config["TIMEZONE"]
    start = datetime.fromtimestamp(timestamp, zone).replace(hour=0, minute=0, second=0, microsecond=0)
    return int(start.timestamp()), int((start + timedelta(days=1)).timestamp())


def classes_on(user_id, timestamp, exclude=0):
    lo, hi = day_bounds(timestamp)
    return many(_MINE + " ORDER BY l.starts_at", user_id, user_id, lo, hi, exclude)


def assert_can_add(user_id, starts_at, duration_min, exclude=0):
    limit = current_app.config["MAX_CLASSES_PER_DAY"]
    require(len(classes_on(user_id, starts_at, exclude)) < limit,
            f"That day already has {limit} classes, which is the daily limit.", 409)
    end = starts_at + duration_min * 60
    for other in many(_MINE, user_id, user_id, starts_at - 86400, end, exclude):
        require(not (other["starts_at"] < end and starts_at < other["starts_at"] + other["duration_min"] * 60),
                "This clashes with another class on your timetable.", 409)
