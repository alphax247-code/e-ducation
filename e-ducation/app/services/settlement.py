"""Lesson billing: hold on booking, then charge or release when the lesson closes."""
from ..core.compat import current_app

from ..db import many, one, run, tx
from ..errors import require
from ..validate import now
from . import ledger


def hold_ref(lesson_id, user_id, attempt):
    return f"{lesson_id}:{user_id}:{attempt}"


def threshold_seconds(lesson):
    return lesson["duration_min"] * 60 * current_app.config["BILLABLE_ATTENDANCE_PERCENT"] // 100


def release(booking, status):
    ref = hold_ref(booking["lesson_id"], booking["user_id"], booking["attempt"])
    ledger.move("release", f"Credits returned for lesson {booking['lesson_id']}",
                ledger.held(booking["user_id"]), ledger.wallet(booking["user_id"]),
                booking["price_cents"], "release:" + ref)
    run("UPDATE bookings SET status=? WHERE lesson_id=? AND user_id=?",
        status, booking["lesson_id"], booking["user_id"])


def close_lesson(lesson_id, final_status="ended"):
    """Settle every held seat exactly once. final_status is 'ended' or 'cancelled'."""
    with tx():
        lesson = one("SELECT * FROM lessons WHERE id=?", lesson_id)
        require(lesson["status"] in ("scheduled", "live"), "This lesson is already closed.", 409)
        need = threshold_seconds(lesson)
        for b in many("SELECT * FROM bookings WHERE lesson_id=? AND status='held'", lesson_id):
            attended = b["seconds"] >= need
            mark = "present" if attended else "partial" if b["seconds"] else "absent"
            if final_status == "ended":
                run("UPDATE bookings SET attendance=COALESCE(attendance,?) WHERE lesson_id=? AND user_id=?",
                    mark, lesson_id, b["user_id"])
            if final_status == "ended" and attended:
                ledger.charge(ledger.held(b["user_id"]), lesson["teacher_id"], b["price_cents"],
                              f"Lesson: {lesson['title']}",
                              "charge:" + hold_ref(lesson_id, b["user_id"], b["attempt"]))
                run("UPDATE bookings SET status='charged' WHERE lesson_id=? AND user_id=?", lesson_id, b["user_id"])
            else:
                release(b, "released" if final_status == "ended" else "cancelled")
        run("UPDATE lessons SET status=?, ended_at=? WHERE id=?", final_status, now(), lesson_id)
