"""Auto-marking, attempt closing, gradebook, and publishing student work to the library."""
from datetime import datetime

from ..core.compat import current_app

from ..db import many, one, run, tx
from ..validate import now

AUTO = ("choice", "truefalse", "short")


def _normal(value):
    return " ".join(value.casefold().split())


def submit(attempt_id):
    """Close an attempt and mark what can be marked automatically."""
    with tx():
        attempt = one("SELECT * FROM attempts WHERE id=?", attempt_id)
        if attempt["status"] != "in_progress":
            return
        manual = False
        for q in many("SELECT * FROM questions WHERE assessment_id=?", attempt["assessment_id"]):
            run("INSERT OR IGNORE INTO answers(attempt_id,question_id) VALUES (?,?)", attempt_id, q["id"])
            a = one("SELECT * FROM answers WHERE attempt_id=? AND question_id=?", attempt_id, q["id"])
            points = None
            if q["type"] in AUTO:
                accepted = [_normal(x) for x in q["answer"].split("|")]
                points = q["points"] if _normal(a["value"]) in accepted else 0
            elif not a["value"].strip() and not a["file_id"]:
                points = 0
            manual = manual or points is None
            run("UPDATE answers SET points=? WHERE attempt_id=? AND question_id=?", points, attempt_id, q["id"])
        run("UPDATE attempts SET status=?, submitted_at=? WHERE id=?",
            "submitted" if manual else "graded", min(now(), attempt["deadline"]), attempt_id)


def score(attempt_id):
    return one("""SELECT COALESCE(SUM(a.points),0) AS got,
                  (SELECT SUM(points) FROM questions WHERE assessment_id=t.assessment_id) AS total
                  FROM attempts t LEFT JOIN answers a ON a.attempt_id=t.id WHERE t.id=?""", attempt_id)


def gradebook(course_id, user_id):
    """Weighted average over released results; a missed, closed assessment counts as zero."""
    rows, earned, weights = [], 0.0, 0
    for a in many("SELECT * FROM assessments WHERE course_id=? AND released=1 ORDER BY closes_at", course_id):
        attempt = one("SELECT * FROM attempts WHERE assessment_id=? AND user_id=?", a["id"], user_id)
        percent = 0.0
        if attempt:
            s = score(attempt["id"])
            percent = 100 * s["got"] / s["total"] if s["total"] else 0.0
        rows.append({"title": a["title"], "kind": a["kind"], "weight": a["weight"],
                     "percent": round(percent, 1), "missed": not attempt})
        earned += percent * a["weight"]
        weights += a["weight"]
    attendance = one("""SELECT COUNT(*) AS total, COALESCE(SUM(b.attendance='present'),0) AS present
        FROM bookings b JOIN lessons l ON l.id=b.lesson_id
        WHERE l.course_id=? AND b.user_id=? AND l.status='ended'""", course_id, user_id)
    return {"results": rows, "final": round(earned / weights, 1) if weights else None,
            "attendance": dict(attendance)}


def publish_to_library(assessment_id):
    """After results are released, consented uploads join the original-work collection."""
    course = one("""SELECT c.category, c.subject, a.title FROM assessments a
                    JOIN courses c ON c.id=a.course_id WHERE a.id=?""", assessment_id)
    rows = many("""SELECT an.file_id, t.user_id, u.name, f.sha256, f.original, t.submitted_at
        FROM answers an JOIN attempts t ON t.id=an.attempt_id JOIN users u ON u.id=t.user_id
        JOIN files f ON f.id=an.file_id WHERE t.assessment_id=? AND an.consent=1""", assessment_id)
    for r in rows:
        # Identical content already catalogued (anyone's) is not original, so it is skipped.
        if one("""SELECT 1 FROM library_items i JOIN files f ON f.id=i.file_id WHERE f.sha256=?""", r["sha256"]):
            continue
        year = datetime.fromtimestamp(r["submitted_at"], current_app.config["TIMEZONE"]).year
        run("""INSERT OR IGNORE INTO library_items(file_id,uploader_id,collection,title,author,year,category,
               subject,description,rights,created_at) VALUES (?,?,'original',?,?,?,?,?,?,'own',?)""",
            r["file_id"], r["user_id"], f"{course['title']}: {r['original'].rsplit('.', 1)[0]}"[:200],
            r["name"], year, course["category"], course["subject"], "Student coursework", now())
