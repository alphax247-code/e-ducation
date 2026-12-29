"""Tests, exams and assignments: authoring, taking, marking and releasing results."""
import json

from ..core.compat import Blueprint, g, jsonify, request

from ..db import many, one, run, tx
from ..errors import require
from ..security import login_required
from ..services import files, grading
from ..validate import body, integer, now, text, when
from .courses import get_course, is_enrolled, own_course

bp = Blueprint("assessments", __name__)
TYPES = ("choice", "truefalse", "short", "essay", "file")


def get_assessment(assessment_id):
    row = one("SELECT * FROM assessments WHERE id=?", assessment_id)
    require(row, "Assessment not found.", 404)
    return row, get_course(row["course_id"])


def own_assessment(assessment_id):
    row, course = get_assessment(assessment_id)
    require(course["teacher_id"] == g.user["id"], "Only this course's teacher can do that.", 403)
    return row


def _question(raw, number):
    require(isinstance(raw, dict), f"Question {number} is invalid.")
    kind = raw.get("type")
    require(kind in TYPES, f"Question {number}: choose a question type.")
    prompt = text(raw, "prompt", f"Question {number}", hi=2000)
    points = integer(raw, "points", f"Question {number} points", 1, 1000)
    options, answer = [], ""
    if kind == "choice":
        options = [str(o).strip() for o in raw.get("options", []) if str(o).strip()]
        require(2 <= len(options) <= 8 and len(set(options)) == len(options),
                f"Question {number} needs 2 to 8 different options.")
        answer = str(raw.get("answer", "")).strip()
        require(answer in options, f"Question {number}: the correct answer must be one of the options.")
    elif kind == "truefalse":
        options, answer = ["True", "False"], str(raw.get("answer", ""))
        require(answer in options, f"Question {number}: mark True or False as correct.")
    elif kind == "short":
        answer = text(raw, "answer", f"Question {number} accepted answer", hi=500)
    return kind, prompt, json.dumps(options), answer, points


@bp.post("/courses/<int:course_id>/assessments")
@login_required
def create(course_id):
    own_course(course_id)
    data = body()
    kind = data.get("kind")
    require(kind in ("test", "exam", "assignment"), "Choose test, exam or assignment.")
    opens, closes = when(data, "opens_at", "Opening time"), when(data, "closes_at", "Closing time")
    require(closes > opens and closes > now(), "The closing time must be after the opening time and in the future.")
    raw = data.get("questions")
    require(isinstance(raw, list) and 1 <= len(raw) <= 100, "Add between 1 and 100 questions.")
    questions = [_question(q, i) for i, q in enumerate(raw, 1)]
    with tx():
        aid = run("""INSERT INTO assessments(course_id,kind,title,instructions,opens_at,closes_at,duration_min,weight)
            VALUES (?,?,?,?,?,?,?,?)""", course_id, kind, text(data, "title", lo=3, hi=120),
            text(data, "instructions", lo=0, hi=3000), opens, closes,
            integer(data, "duration_min", "Time limit in minutes", 1, 43200),
            integer(data, "weight", "Weight", 1, 100)).lastrowid
        for position, q in enumerate(questions):
            run("INSERT INTO questions(assessment_id,position,type,prompt,options,answer,points) VALUES (?,?,?,?,?,?,?)",
                aid, position, *q)
    return jsonify(id=aid), 201


def _paper(assessment_id, attempt):
    rows = many("SELECT id,type,prompt,options,points FROM questions WHERE assessment_id=? ORDER BY position",
                assessment_id)
    for q in rows:
        q["options"] = json.loads(q["options"])
        a = attempt and one("""SELECT a.value, a.points AS got, a.feedback, f.original AS filename FROM answers a
            LEFT JOIN files f ON f.id=a.file_id WHERE attempt_id=? AND question_id=?""", attempt["id"], q["id"])
        q.update(dict(a) if a else {"value": "", "got": None, "feedback": "", "filename": None})
    return rows


@bp.get("/assessments/<int:assessment_id>")
@login_required
def view(assessment_id):
    row, course = get_assessment(assessment_id)
    owner = course["teacher_id"] == g.user["id"]
    require(owner or is_enrolled(course["id"], g.user["id"]), "Enrol in the course first.", 403)
    attempt = one("SELECT * FROM attempts WHERE assessment_id=? AND user_id=?", assessment_id, g.user["id"])
    if attempt and attempt["status"] == "in_progress" and now() > attempt["deadline"]:
        grading.submit(attempt["id"])
        attempt = one("SELECT * FROM attempts WHERE id=?", attempt["id"])
    result = {"assessment": dict(row), "course": course["title"], "owner": owner, "now": now(),
              "attempt": dict(attempt) if attempt else None, "questions": []}
    if attempt:
        result["questions"] = _paper(assessment_id, attempt)
        if row["released"] and attempt["status"] != "in_progress":
            result["score"] = dict(grading.score(attempt["id"]))
        else:
            for q in result["questions"]:
                q["got"], q["feedback"] = None, ""
    return jsonify(result)


@bp.post("/assessments/<int:assessment_id>/begin")
@login_required
def begin(assessment_id):
    row, course = get_assessment(assessment_id)
    require(is_enrolled(course["id"], g.user["id"]), "Enrol in the course first.", 403)
    require(row["opens_at"] <= now() < row["closes_at"] and not row["released"],
            "This assessment is not open.", 409)
    deadline = min(row["closes_at"], now() + row["duration_min"] * 60)
    run("INSERT INTO attempts(assessment_id,user_id,started_at,deadline) VALUES (?,?,?,?)",
        assessment_id, g.user["id"], now(), deadline)
    return jsonify(deadline=deadline), 201


def _open_attempt(assessment_id):
    attempt = one("SELECT * FROM attempts WHERE assessment_id=? AND user_id=?", assessment_id, g.user["id"])
    require(attempt and attempt["status"] == "in_progress", "You have no open attempt.", 409)
    if now() > attempt["deadline"] + 10:  # small allowance for slow networks
        grading.submit(attempt["id"])
        require(False, "Time is up. Your saved answers were submitted.", 409)
    return attempt


def _question_of(assessment_id, question_id):
    q = one("SELECT * FROM questions WHERE id=? AND assessment_id=?", question_id, assessment_id)
    require(q, "Question not found.", 404)
    return q


@bp.post("/assessments/<int:assessment_id>/answers/<int:question_id>")
@login_required
def save_answer(assessment_id, question_id):
    attempt = _open_attempt(assessment_id)
    q = _question_of(assessment_id, question_id)
    if q["type"] == "file":
        require(request.form.get("consent") == "yes",
                "Confirm that this is your own work and may be added to the library.")
        with tx():
            file_id = files.save(request.files.get("file"), g.user["id"])
            run("""INSERT INTO answers(attempt_id,question_id,file_id,consent) VALUES (?,?,?,1)
                ON CONFLICT(attempt_id,question_id) DO UPDATE SET file_id=excluded.file_id, consent=1""",
                attempt["id"], question_id, file_id)
    else:
        value = text(body(), "value", "Answer", lo=0, hi=20000)
        run("""INSERT INTO answers(attempt_id,question_id,value) VALUES (?,?,?)
               ON CONFLICT(attempt_id,question_id) DO UPDATE SET value=excluded.value""",
            attempt["id"], question_id, value)
    return jsonify(ok=True)


@bp.post("/assessments/<int:assessment_id>/submit")
@login_required
def submit(assessment_id):
    grading.submit(_open_attempt(assessment_id)["id"])
    return jsonify(ok=True)


@bp.get("/assessments/<int:assessment_id>/attempts")
@login_required
def attempts(assessment_id):
    row = own_assessment(assessment_id)
    rows = many("""SELECT t.*, u.name FROM attempts t JOIN users u ON u.id=t.user_id
                   WHERE t.assessment_id=? ORDER BY u.name""", assessment_id)
    for t in rows:
        t["score"] = dict(grading.score(t["id"]))
        t["questions"] = _paper(assessment_id, t) if t["status"] != "in_progress" else []
    return jsonify(assessment=dict(row), attempts=rows)


@bp.post("/attempts/<int:attempt_id>/grade")
@login_required
def grade(attempt_id):
    attempt = one("SELECT * FROM attempts WHERE id=?", attempt_id)
    require(attempt, "Attempt not found.", 404)
    own_assessment(attempt["assessment_id"])
    require(attempt["status"] != "in_progress", "The student is still working.", 409)
    data = body()
    q = _question_of(attempt["assessment_id"], integer(data, "question_id"))
    try:
        points = float(data.get("points"))
    except (TypeError, ValueError):
        points = -1.0
    require(0 <= points <= q["points"], f"Points must be between 0 and {q['points']}.")
    with tx():
        run("UPDATE answers SET points=?, feedback=? WHERE attempt_id=? AND question_id=?",
            points, text(data, "feedback", lo=0, hi=3000), attempt_id, q["id"])
        if not one("SELECT 1 FROM answers WHERE attempt_id=? AND points IS NULL", attempt_id):
            run("UPDATE attempts SET status='graded' WHERE id=?", attempt_id)
    return jsonify(ok=True)


@bp.post("/assessments/<int:assessment_id>/release")
@login_required
def release(assessment_id):
    row = own_assessment(assessment_id)
    require(now() >= row["closes_at"], "Results can be released after the closing time.", 409)
    with tx():
        for t in many("SELECT id FROM attempts WHERE assessment_id=? AND status='in_progress'", assessment_id):
            grading.submit(t["id"])
        require(not one("SELECT 1 FROM attempts WHERE assessment_id=? AND status!='graded'", assessment_id),
                "Mark every submission before releasing results.", 409)
        run("UPDATE assessments SET released=1 WHERE id=?", assessment_id)
        grading.publish_to_library(assessment_id)
    return jsonify(ok=True)


@bp.get("/attempts/<int:attempt_id>/files/<int:question_id>")
@login_required
def answer_file(attempt_id, question_id):
    row = one("""SELECT f.*, t.user_id, t.assessment_id FROM answers a JOIN attempts t ON t.id=a.attempt_id
        JOIN files f ON f.id=a.file_id WHERE a.attempt_id=? AND a.question_id=?""", attempt_id, question_id)
    require(row, "File not found.", 404)
    if row["user_id"] != g.user["id"]:
        own_assessment(row["assessment_id"])
    return files.download(row)
