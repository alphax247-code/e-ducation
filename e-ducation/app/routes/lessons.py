"""Scheduling, booking (credit hold), cancellation, start/end and attendance."""
from ..core.compat import Blueprint, current_app, g, jsonify, request

from ..db import many, one, run, tx
from ..errors import require
from ..security import login_required, require_subscription
from ..services import ledger, limits, room, schools, settlement
from ..validate import body, cents, integer, now, text, when
from .courses import get_course, is_enrolled, own_course

bp = Blueprint("lessons", __name__)


def get_lesson(lesson_id):
    row = one("SELECT * FROM lessons WHERE id=?", lesson_id)
    require(row, "Lesson not found.", 404)
    return row


def own_lesson(lesson_id):
    lesson = get_lesson(lesson_id)
    require(lesson["teacher_id"] == g.user["id"], "Only this lesson's teacher can do that.", 403)
    return lesson


@bp.get("/timetable")
@login_required
def timetable():
    uid = g.user["id"]
    stamp = when(request.args, "date", "Date") if request.args.get("date") else now()
    lo, hi = limits.day_bounds(stamp)
    rows = many("""SELECT l.*, c.title AS course, u.name AS teacher FROM lessons l
        JOIN courses c ON c.id=l.course_id JOIN users u ON u.id=l.teacher_id
        WHERE l.status!='cancelled' AND l.starts_at>=? AND l.starts_at<? AND (l.teacher_id=?
        OR EXISTS (SELECT 1 FROM bookings b WHERE b.lesson_id=l.id AND b.user_id=? AND b.status!='cancelled'))
        ORDER BY l.starts_at""", lo, hi, uid, uid)
    upcoming = many("""SELECT l.*, c.title AS course, u.name AS teacher FROM lessons l
        JOIN courses c ON c.id=l.course_id JOIN users u ON u.id=l.teacher_id
        WHERE l.status IN ('scheduled','live') AND l.starts_at>=? AND (l.teacher_id=?
        OR EXISTS (SELECT 1 FROM bookings b WHERE b.lesson_id=l.id AND b.user_id=? AND b.status='held'))
        ORDER BY l.starts_at LIMIT 20""", hi, uid, uid)
    return jsonify(day=lo, classes=rows, upcoming=upcoming)


@bp.post("/courses/<int:course_id>/lessons")
@login_required
def schedule(course_id):
    course = own_course(course_id)
    if not course["school_id"]:      # a school teacher is covered by the school, not by a personal subscription
        require_subscription(g.user["id"])
    else:
        require(schools.member_of(course["school_id"], g.user["id"]), "You are no longer part of this school.", 403)
    data = body()
    title = text(data, "title", lo=3, hi=120)
    starts = when(data, "starts_at", "Start time")
    duration = integer(data, "duration_min", "Length in minutes", 10, 240)
    price = cents(data, "price", "Credits", hi=100_000) if data.get("price") else course["price_cents"]
    require(starts > now() - 300, "Pick a start time in the future.")
    require(starts < now() + 366 * 86400, "Pick a date within the next year.")
    with tx():
        limits.assert_can_add(g.user["id"], starts, duration)
        lid = run("""INSERT INTO lessons(course_id,teacher_id,title,starts_at,duration_min,price_cents)
                     VALUES (?,?,?,?,?,?)""", course_id, g.user["id"], title, starts, duration, price).lastrowid
    return jsonify(id=lid), 201


@bp.post("/lessons/<int:lesson_id>/book")
@login_required
def book(lesson_id):
    uid = g.user["id"]
    with tx():
        lesson = get_lesson(lesson_id)
        course = get_course(lesson["course_id"])
        require(lesson["teacher_id"] != uid, "You teach this lesson.")
        require(not course["school_id"] or is_enrolled(course["id"], uid), "This lesson is for the school's own students.", 403)
        require(lesson["status"] in ("scheduled", "live"), "This lesson is closed.", 409)
        old = one("SELECT * FROM bookings WHERE lesson_id=? AND user_id=?", lesson_id, uid)
        require(not old or old["status"] == "cancelled", "You already have a seat.", 409)
        taken = one("SELECT COUNT(*) AS n FROM bookings WHERE lesson_id=? AND status='held'", lesson_id)["n"]
        require(taken < course["capacity"], "This lesson is full.", 409)
        limits.assert_can_add(uid, lesson["starts_at"], lesson["duration_min"])
        attempt = old["attempt"] + 1 if old else 1
        ledger.move("hold", f"Seat reserved: {lesson['title']}", ledger.wallet(uid), ledger.held(uid),
                    lesson["price_cents"], "hold:" + settlement.hold_ref(lesson_id, uid, attempt))
        run("""INSERT INTO bookings(lesson_id,user_id,status,price_cents,attempt) VALUES (?,?,'held',?,?)
               ON CONFLICT(lesson_id,user_id) DO UPDATE SET status='held', attempt=excluded.attempt,
               price_cents=excluded.price_cents""", lesson_id, uid, lesson["price_cents"], attempt)
        run("INSERT OR IGNORE INTO enrollments VALUES (?,?,?)", course["id"], uid, now())
    return jsonify(ok=True), 201


@bp.post("/lessons/<int:lesson_id>/unbook")
@login_required
def unbook(lesson_id):
    with tx():
        lesson = get_lesson(lesson_id)
        b = one("SELECT * FROM bookings WHERE lesson_id=? AND user_id=? AND status='held'", lesson_id, g.user["id"])
        require(b, "You have no seat to cancel.", 404)
        require(lesson["status"] == "scheduled", "The lesson has started. Credits settle when it ends.", 409)
        settlement.release(b, "cancelled")
    return jsonify(ok=True)


@bp.post("/lessons/<int:lesson_id>/start")
@login_required
def start(lesson_id):
    lesson = own_lesson(lesson_id)
    require_subscription(g.user["id"])
    require(lesson["status"] in ("scheduled", "live"), "This lesson is closed.", 409)
    early = lesson["starts_at"] - current_app.config["JOIN_EARLY_SECONDS"]
    require(now() >= early, "You can open the classroom 10 minutes before the start.", 409)
    run("UPDATE lessons SET status='live', started_at=COALESCE(started_at,?) WHERE id=?", now(), lesson_id)
    return jsonify(ok=True)


@bp.post("/lessons/<int:lesson_id>/end")
@login_required
def end(lesson_id):
    lesson = own_lesson(lesson_id)
    require(lesson["status"] == "live", "Only a live lesson can be ended.", 409)
    settlement.close_lesson(lesson_id, "ended")
    room.drop(lesson_id)
    return jsonify(ok=True)


@bp.post("/lessons/<int:lesson_id>/cancel")
@login_required
def cancel(lesson_id):
    lesson = own_lesson(lesson_id)
    require(lesson["status"] == "scheduled", "Only a lesson that has not started can be cancelled.", 409)
    settlement.close_lesson(lesson_id, "cancelled")
    return jsonify(ok=True)


@bp.get("/lessons/<int:lesson_id>/attendance")
@login_required
def attendance(lesson_id):
    lesson = own_lesson(lesson_id)
    rows = many("""SELECT b.user_id, u.name, b.status, b.seconds, b.attendance FROM bookings b
        JOIN users u ON u.id=b.user_id WHERE b.lesson_id=? AND b.status!='cancelled' ORDER BY u.name""", lesson_id)
    return jsonify(lesson=dict(lesson), needed_seconds=settlement.threshold_seconds(lesson), students=rows)


@bp.post("/lessons/<int:lesson_id>/attendance")
@login_required
def mark(lesson_id):
    """Teachers may correct the register. Billing always follows measured time, never this mark."""
    own_lesson(lesson_id)
    data = body()
    value = data.get("attendance")
    require(value in ("present", "partial", "absent", "excused"), "Choose a valid attendance mark.")
    done = run("UPDATE bookings SET attendance=? WHERE lesson_id=? AND user_id=? AND status!='cancelled'",
               value, lesson_id, integer(data, "user_id")).rowcount
    require(done, "That student has no seat in this lesson.", 404)
    return jsonify(ok=True)
