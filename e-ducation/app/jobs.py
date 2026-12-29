"""Background housekeeping thread: close forgotten lessons and expired attempts."""
import logging
import threading
import time

from .core.compat import current_app

from .db import many, one, run
from .services import backup, grading, inform, payments, payouts, room, settlement
from .validate import now


LAST = 0


def remind(current):
    """24-hour and 1-hour reminders to booked students; a nudge to teachers whose plan is not published."""
    for l in many("""SELECT l.*, c.title AS course FROM lessons l JOIN courses c ON c.id=l.course_id
                     WHERE l.status='scheduled' AND l.starts_at > ? AND l.starts_at <= ?""", current, current + 86400):
        kind = "1h" if l["starts_at"] - current <= 3600 else "24h"
        params = {"lesson": l["title"], "course": l["course"], "when": inform.when_text(l["starts_at"])}
        for b in many("SELECT user_id FROM bookings WHERE lesson_id=? AND status='held'", l["id"]):
            if not one("SELECT 1 FROM reminders_sent WHERE lesson_id=? AND user_id=? AND kind=?", l["id"], b["user_id"], kind):
                run("INSERT INTO reminders_sent VALUES (?,?,?)", l["id"], b["user_id"], kind)
                inform.tell(b["user_id"], "reminder", params, f"#/lesson/{l['id']}", email_key="reminder", sms=kind == "1h")
        if not one("SELECT 1 FROM reminders_sent WHERE lesson_id=? AND user_id=? AND kind='plan'", l["id"], l["teacher_id"]) and \
                not one("SELECT 1 FROM lesson_plans WHERE lesson_id=? AND status='published'", l["id"]):
            run("INSERT INTO reminders_sent VALUES (?,?,'plan')", l["id"], l["teacher_id"])
            inform.tell(l["teacher_id"], "plan_missing", params, f"#/lesson/{l['id']}")


def tidy_chats(current):
    """End chats nobody has touched for a while so the queue stays honest."""
    for c in many("""SELECT id FROM chats WHERE (status='active' AND last_message_at < ?) OR (status='waiting' AND last_message_at < ?)""",
                  current - 2 * 3600, current - 24 * 3600):
        run("UPDATE chats SET status='closed', closed_at=? WHERE id=?", current, c["id"])
        run("INSERT INTO chat_messages(chat_id,sender,body,created_at) VALUES (?,'system','sys:idle',?)", c["id"], current)


def tick():
    global LAST
    current = LAST = now()
    extra = current_app.config["AUTO_END_GRACE_SECONDS"]
    for l in many("SELECT * FROM lessons WHERE status IN ('scheduled','live')"):
        end = l["starts_at"] + l["duration_min"] * 60
        if current > end + extra:
            settlement.close_lesson(l["id"], "ended" if l["status"] == "live" else "cancelled")
            room.drop(l["id"])
    remind(current)
    for job in (payments.reconcile, payouts.reconcile):
        try:
            job()
        except Exception:
            logging.exception("money reconcile failed")
    tidy_chats(current)
    try:
        if backup.due(current):
            path = backup.make_backup()
            if not backup.verify(path)["ok"]:
                logging.error("backup %s failed its integrity check", path)
    except Exception:
        logging.exception("scheduled backup failed")
    run("""UPDATE recordings SET status='ready' WHERE status='recording' AND lesson_id IN
        (SELECT id FROM lessons WHERE status='ended' AND ended_at < ?)""", current - 48 * 3600)
    for a in many("SELECT id FROM attempts WHERE status='in_progress' AND deadline < ?", now() - 15):
        grading.submit(a["id"])


def start(app):
    def loop():
        while True:
            try:
                with app.app_context():
                    tick()
            except Exception:  # keep the thread alive; the error is logged
                logging.exception("background job failed")
            time.sleep(30)
    threading.Thread(target=loop, daemon=True).start()
