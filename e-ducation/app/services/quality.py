"""Connection-quality samples measured by the teacher's browser for each student link."""
from ..db import one, run
from ..validate import now


def _number(value, lo, hi):
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if lo <= number <= hi else None


def record(lesson_id, samples):
    for s in samples[:40]:
        if not isinstance(s, dict):
            continue
        uid, tier = _number(s.get("user"), 1, 1e12), _number(s.get("tier"), 0, 4)
        if uid is None or tier is None:
            continue
        if not one("SELECT 1 FROM bookings WHERE lesson_id=? AND user_id=?", lesson_id, int(uid)):
            continue
        # At most one sample per student every ten seconds.
        if one("SELECT 1 FROM quality_samples WHERE lesson_id=? AND user_id=? AND created_at>?",
               lesson_id, int(uid), now() - 10):
            continue
        run("INSERT INTO quality_samples(lesson_id,user_id,tier,loss,rtt,kbps,created_at) VALUES (?,?,?,?,?,?,?)",
            lesson_id, int(uid), int(tier), _number(s.get("loss"), 0, 1), _number(s.get("rtt"), 0, 60000),
            _number(s.get("kbps"), 0, 100000), now())
