"""Class plans and the teacher's scheduler. Students see a plan only once the teacher publishes it."""
import json
from datetime import datetime, timedelta, timezone

from ..core.compat import Blueprint, Response, current_app, g, jsonify

from ..db import many, one, run, tx
from ..errors import require
from ..security import login_required, require_subscription
from ..services import inform, limits
from ..validate import body, cents, integer, now, text, when
from .courses import get_course, own_course
from .lessons import get_lesson, own_lesson

bp = Blueprint("plans", __name__)
FIELDS = ("objectives", "prepare", "materials", "homework")


def _clean_plan(data, duration, publishing):
    agenda = data.get("agenda") or []
    require(isinstance(agenda, list) and len(agenda) <= 12, "An agenda can have up to 12 steps.")
    steps = []
    for i, s in enumerate(agenda, 1):
        require(isinstance(s, dict), f"Step {i} is invalid.")
        steps.append({"topic": text(s, "topic", f"Step {i}", hi=120), "minutes": integer(s, "minutes", f"Step {i} minutes", 1, 240)})
    require(sum(s["minutes"] for s in steps) <= duration, f"The agenda adds up to more than the lesson length ({duration} minutes).")
    values = {f: text(data, f, f.capitalize(), lo=0, hi=2000) for f in FIELDS}
    ids = [integer({"v": i}, "v", "Library item") for i in (data.get("library_ids") or [])][:8]
    for i in ids:
        require(one("SELECT 1 FROM library_items WHERE id=? AND removed=0", i), "One of the library items no longer exists.")
    require(not publishing or len(values["objectives"]) >= 10, "Say what students will achieve (at least 10 characters) before publishing.")
    return values, steps, ids


def _store(lesson, data, publish):
    """Save the plan; tell students when a published plan appears or changes."""
    values, steps, ids = _clean_plan(data, lesson["duration_min"], publish)
    old = one("SELECT * FROM lesson_plans WHERE lesson_id=?", lesson["id"])
    content = {**values, "agenda": json.dumps(steps), "library_ids": json.dumps(ids)}
    was_public = bool(old and old["status"] == "published")
    changed = not old or any(str(old[k]) != str(v) for k, v in content.items())
    status = "published" if (publish or was_public) else "draft"
    if old:
        run("""UPDATE lesson_plans SET objectives=?, prepare=?, materials=?, homework=?, agenda=?, library_ids=?, status=?,
               published_at=COALESCE(published_at, ?), updated_at=?, version=version+? WHERE lesson_id=?""",
            values["objectives"], values["prepare"], values["materials"], values["homework"], content["agenda"], content["library_ids"],
            status, now() if status == "published" else None, now(), 1 if changed else 0, lesson["id"])
    else:
        run("""INSERT INTO lesson_plans(lesson_id,objectives,prepare,materials,homework,agenda,library_ids,status,published_at,updated_at)
               VALUES (?,?,?,?,?,?,?,?,?,?)""", lesson["id"], values["objectives"], values["prepare"], values["materials"], values["homework"],
            content["agenda"], content["library_ids"], status, now() if status == "published" else None, now())
    if status == "published" and (not was_public or changed):
        kind = "plan_updated" if was_public else "plan_published"
        course = get_course(lesson["course_id"])
        for r in many("""SELECT user_id FROM enrollments WHERE course_id=? UNION SELECT user_id FROM bookings
                         WHERE lesson_id=? AND status IN ('held','charged')""", lesson["course_id"], lesson["id"]):
            inform.tell(r["user_id"], kind, {"lesson": lesson["title"], "course": course["title"], "when": inform.when_text(lesson["starts_at"]),
                                             "objectives": values["objectives"][:140]}, f"#/lesson/{lesson['id']}",
                        email_key="plan" if kind == "plan_published" else None)
    return status


def _can_view(lesson, plan):
    if lesson["teacher_id"] == g.user["id"]:
        return True
    if not plan or plan["status"] != "published":
        return False
    return bool(one("SELECT 1 FROM enrollments WHERE course_id=? AND user_id=?", lesson["course_id"], g.user["id"]))


@bp.get("/lessons/<int:lesson_id>/plan")
@login_required
def view(lesson_id):
    lesson = get_lesson(lesson_id)
    course = get_course(lesson["course_id"])
    plan = one("SELECT * FROM lesson_plans WHERE lesson_id=?", lesson_id)
    require(_can_view(lesson, plan), "The teacher has not shared a plan for this lesson yet.", 404 if plan else 403)
    out = {"lesson": lesson, "course": {"id": course["id"], "title": course["title"], "teacher": course["teacher"]},
           "owner": lesson["teacher_id"] == g.user["id"], "plan": None,
           "booking": (one("SELECT status FROM bookings WHERE lesson_id=? AND user_id=?", lesson_id, g.user["id"]) or {}).get("status")}
    if plan:
        ids = json.loads(plan["library_ids"])
        out["plan"] = {**plan, "agenda": json.loads(plan["agenda"]), "library": [
            one("SELECT id, title, author, year FROM library_items WHERE id=? AND removed=0", i) for i in ids if one("SELECT 1 FROM library_items WHERE id=? AND removed=0", i)]}
    return jsonify(out)


@bp.post("/lessons/<int:lesson_id>/plan")
@login_required
def save(lesson_id):
    lesson = own_lesson(lesson_id)
    require(lesson["status"] in ("scheduled", "live"), "A finished lesson's plan can no longer change.", 409)
    data = body()
    with tx():
        status = _store(lesson, data, bool(data.get("publish")))
    return jsonify(status=status)


@bp.post("/courses/<int:course_id>/schedule")
@login_required
def schedule(course_id):
    """Create the next lesson with its plan, optionally repeating weekly."""
    course = own_course(course_id)
    require_subscription(g.user["id"])
    data = body()
    title = text(data, "title", lo=3, hi=120)
    start = when(data, "starts_at", "Start time")
    duration = integer(data, "duration_min", "Length in minutes", 10, 240)
    price = cents(data, "price", "Credits", hi=100_000) if data.get("price") else course["price_cents"]
    repeat = integer(data, "repeat_weeks", "Repeat for", 0, 11) if data.get("repeat_weeks") not in (None, "") else 0
    require(start > now() - 300 and start < now() + 366 * 86400, "Pick a start time within the next year.")
    created = []
    with tx():
        for n in range(repeat + 1):
            at = int((datetime.fromtimestamp(start, current_app.config["TIMEZONE"]) + timedelta(weeks=n)).timestamp())
            try:
                limits.assert_can_add(g.user["id"], at, duration)
            except Exception as exc:
                raise type(exc)(f"{exc.args[0]} (lesson {n + 1} of {repeat + 1}, {inform.when_text(at)}). Nothing was scheduled.", getattr(exc, "status", 409))
            lid = run("INSERT INTO lessons(course_id,teacher_id,title,starts_at,duration_min,price_cents) VALUES (?,?,?,?,?,?)",
                      course_id, g.user["id"], title if n == 0 else f"{title} ({n + 1})", at, duration, price).lastrowid
            created.append(lid)
            if n == 0:
                _store(get_lesson(lid), data, bool(data.get("publish")))
            elif any(data.get(f) for f in FIELDS):
                _store(get_lesson(lid), {**data, "publish": False}, False)   # later weeks: a draft to refine
    return jsonify(ids=created), 201


@bp.post("/lessons/<int:lesson_id>/reschedule")
@login_required
def reschedule(lesson_id):
    lesson = own_lesson(lesson_id)
    require(lesson["status"] == "scheduled", "Only a lesson that has not started can move.", 409)
    data = body()
    start = when(data, "starts_at", "New start time")
    require(start > now() - 300, "Pick a start time in the future.")
    held = many("SELECT user_id FROM bookings WHERE lesson_id=? AND status='held'", lesson_id)
    with tx():
        limits.assert_can_add(g.user["id"], start, lesson["duration_min"], exclude=lesson_id)
        blocked = 0
        for h in held:
            try:
                limits.assert_can_add(h["user_id"], start, lesson["duration_min"], exclude=lesson_id)
            except Exception:
                blocked += 1
        require(not blocked, f"{blocked} booked student(s) already have a class then. Pick another time or cancel their seats.", 409)
        run("UPDATE lessons SET starts_at=? WHERE id=?", start, lesson_id)
        run("DELETE FROM reminders_sent WHERE lesson_id=?", lesson_id)
        course = get_course(lesson["course_id"])
        recipients = {h["user_id"] for h in held} | {r["user_id"] for r in many("SELECT user_id FROM enrollments WHERE course_id=?", lesson["course_id"])}
        for uid in recipients:
            inform.tell(uid, "rescheduled", {"lesson": lesson["title"], "course": course["title"], "was": inform.when_text(lesson["starts_at"]),
                                             "when": inform.when_text(start)}, f"#/course/{course['id']}")
    return jsonify(ok=True)


@bp.get("/next")
@login_required
def whats_next():
    """What a person should look at next: their upcoming lessons with plans, and planning gaps for teachers."""
    uid = g.user["id"]
    rows = many("""SELECT l.id, l.title, l.starts_at, l.duration_min, l.status, c.id AS course_id, c.title AS course, u.name AS teacher,
        p.status AS plan_status, p.objectives, p.version, b.status AS booking, l.teacher_id=? AS mine
        FROM lessons l JOIN courses c ON c.id=l.course_id JOIN users u ON u.id=l.teacher_id
        LEFT JOIN lesson_plans p ON p.lesson_id=l.id LEFT JOIN bookings b ON b.lesson_id=l.id AND b.user_id=?
        WHERE l.status IN ('scheduled','live') AND l.starts_at < ? AND (l.teacher_id=? OR b.status='held'
          OR c.id IN (SELECT course_id FROM enrollments WHERE user_id=?))
        ORDER BY l.starts_at LIMIT 12""", uid, uid, now() + 30 * 86400, uid, uid)
    learning = [r for r in rows if not r["mine"] and r["plan_status"] == "published" or (not r["mine"] and r["booking"])]
    for r in learning:
        if r["plan_status"] != "published":
            r["objectives"] = None
    teaching = [r for r in rows if r["mine"]]
    gaps = many("""SELECT c.id, c.title FROM courses c WHERE c.teacher_id=? AND NOT EXISTS
        (SELECT 1 FROM lessons l WHERE l.course_id=c.id AND l.status IN ('scheduled','live'))""", uid)
    return jsonify(learning=learning, teaching=teaching, unscheduled_courses=gaps)


@bp.get("/lessons/<int:lesson_id>/calendar.ics")
@login_required
def calendar(lesson_id):
    lesson = get_lesson(lesson_id)
    course = get_course(lesson["course_id"])
    require(lesson["teacher_id"] == g.user["id"] or one("SELECT 1 FROM enrollments WHERE course_id=? AND user_id=?", course["id"], g.user["id"]), "Not your lesson.", 403)
    fmt = lambda t: datetime.fromtimestamp(t, timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    esc = lambda s: str(s).replace("\\", "\\\\").replace(";", "\\;").replace(",", "\\,").replace("\n", "\\n")
    lines = ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//e-Ducation//EN", "BEGIN:VEVENT", f"UID:lesson-{lesson_id}@e-ducation",
             f"DTSTAMP:{fmt(now())}", f"DTSTART:{fmt(lesson['starts_at'])}", f"DTEND:{fmt(lesson['starts_at'] + lesson['duration_min'] * 60)}",
             f"SUMMARY:{esc(course['title'] + ': ' + lesson['title'])}", "BEGIN:VALARM", "TRIGGER:-PT15M", "ACTION:DISPLAY", "DESCRIPTION:Class starts soon", "END:VALARM", "END:VEVENT", "END:VCALENDAR"]
    return Response("\r\n".join(lines) + "\r\n", mimetype="text/calendar", headers={"Content-Disposition": f"attachment; filename=lesson-{lesson_id}.ics"})
