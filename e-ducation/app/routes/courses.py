"""Create course / new subject, catalogue and course page."""
from ..core.compat import Blueprint, current_app, g, jsonify, request

from ..db import many, one, run
from ..errors import require
from ..security import login_required, require_subscription
from ..services import grading, schools
from ..validate import body, cents, integer, now, text

bp = Blueprint("courses", __name__)

_LIST = """SELECT c.*, u.name AS teacher,
  (SELECT COUNT(*) FROM enrollments e WHERE e.course_id=c.id) AS students
  FROM courses c JOIN users u ON u.id=c.teacher_id"""


def get_course(course_id):
    row = one(_LIST + " WHERE c.id=?", course_id)
    require(row, "Course not found.", 404)
    return row


def own_course(course_id):
    course = get_course(course_id)
    require(course["teacher_id"] == g.user["id"], "Only this course's teacher can do that.", 403)
    return course


def is_enrolled(course_id, user_id):
    return bool(one("SELECT 1 FROM enrollments WHERE course_id=? AND user_id=?", course_id, user_id))


@bp.get("/courses")
@login_required
def catalogue():
    q = f"%{request.args.get('q', '').strip()}%"
    category = request.args.get("category", "")
    return jsonify(many(_LIST + """ WHERE (c.title LIKE ? OR c.subject LIKE ? OR u.name LIKE ?)
        AND (?='' OR c.category=?) AND c.school_id IS NULL ORDER BY c.id DESC LIMIT 100""", q, q, q, category, category))


@bp.get("/my/courses")
@login_required
def mine():
    uid = g.user["id"]
    return jsonify(teaching=many(_LIST + " WHERE c.teacher_id=? ORDER BY c.id DESC", uid),
                   learning=many(_LIST + """ JOIN enrollments en ON en.course_id=c.id
                                 WHERE en.user_id=? ORDER BY en.created_at DESC""", uid))


@bp.post("/courses")
@login_required
def create():
    require_subscription(g.user["id"])
    data = body()
    category = data.get("category")
    require(category in current_app.config["CATEGORIES"], "Choose a category from the list.")
    values = (
        g.user["id"], text(data, "title", lo=3, hi=120), text(data, "subject", lo=2, hi=80), category,
        text(data, "level", hi=40), text(data, "language", hi=40),
        text(data, "description", lo=20, hi=3000),
        text(data, "experience", "Your experience with this subject", lo=20, hi=2000),
        text(data, "syllabus", lo=20, hi=5000),
        cents(data, "price", "Credits per lesson", hi=100_000),
        integer(data, "capacity", "Seats per lesson", 1, current_app.config["MAX_ROOM_STUDENTS"]), now())
    cid = run("""INSERT INTO courses(teacher_id,title,subject,category,level,language,description,experience,
                 syllabus,price_cents,capacity,created_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)""", *values).lastrowid
    return jsonify(id=cid), 201


@bp.get("/courses/<int:course_id>")
@login_required
def detail(course_id):
    course = dict(get_course(course_id))
    uid = g.user["id"]
    owner = course["teacher_id"] == uid
    enrolled = is_enrolled(course_id, uid)
    require(not course["school_id"] or owner or enrolled or schools.member_of(course["school_id"], uid), "Course not found.", 404)
    lessons = many("""SELECT l.*, b.status AS my_booking, p.status AS plan_status,
        CASE WHEN p.status='published' OR l.teacher_id=? THEN p.objectives END AS objectives,
        (SELECT COUNT(*) FROM bookings x WHERE x.lesson_id=l.id AND x.status IN ('held','charged')) AS booked,
        (SELECT r.id FROM recordings r WHERE r.lesson_id=l.id AND r.status='ready' AND r.size>0
          ORDER BY r.id DESC LIMIT 1) AS recording_id
        FROM lessons l LEFT JOIN bookings b ON b.lesson_id=l.id AND b.user_id=?
        LEFT JOIN lesson_plans p ON p.lesson_id=l.id
        WHERE l.course_id=? ORDER BY l.starts_at DESC""", uid, uid, course_id)
    assessments = many("""SELECT a.*, t.status AS my_status FROM assessments a
        LEFT JOIN attempts t ON t.assessment_id=a.id AND t.user_id=? WHERE a.course_id=?
        ORDER BY a.opens_at DESC""", uid, course_id) if owner or enrolled else []
    return jsonify(course=course, owner=owner, enrolled=enrolled, lessons=lessons, assessments=assessments,
                   gradebook=grading.gradebook(course_id, uid) if enrolled else None)


@bp.post("/courses/<int:course_id>/enroll")
@login_required
def enroll(course_id):
    course = get_course(course_id)
    require(course["teacher_id"] != g.user["id"], "You teach this course.")
    require(not course["school_id"], "This course is for the school's own students.", 403)
    run("INSERT OR IGNORE INTO enrollments VALUES (?,?,?)", course_id, g.user["id"], now())
    return jsonify(ok=True)


@bp.get("/courses/<int:course_id>/students")
@login_required
def students(course_id):
    own_course(course_id)
    rows = many("""SELECT u.id, u.name FROM enrollments e JOIN users u ON u.id=e.user_id
                   WHERE e.course_id=? ORDER BY u.name""", course_id)
    for r in rows:
        r.update(grading.gradebook(course_id, r["id"]))
    return jsonify(rows)
