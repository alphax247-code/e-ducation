"""Terms, report cards, transcripts and moving a class up a year. Every look at a student's marks by someone else is logged."""
from ..core.compat import Blueprint, current_app, g, jsonify

from ..db import many, one, run, tx
from ..errors import require
from ..security import login_required
from ..services import grading, schools as S
from ..validate import body, integer, now, text

bp = Blueprint("school_records", __name__)
LEAD = S.LEADERS


def _may_read(school, me, target, guardian=False):
    """Marks are read by the student, their guardians, the leaders of their location and their class director. Clerks and teachers do not."""
    if me and me["user_id"] == target["user_id"]:
        return "self"
    if guardian:
        return "guardian"
    if not me:
        return None
    if me["role"] in LEAD and S.reach(me, target):
        return "leader"
    if me["role"] == "class_director" and target["class_id"] and one("SELECT 1 FROM school_class_directors WHERE class_id=? AND member_id=?", target["class_id"], me["id"]):
        return "class_director"
    return None


def student_report(school, target, term):
    """Subject finals for a term: frozen when the term is closed, otherwise live."""
    rows = []
    if term and term["status"] == "closed":
        rows = many("SELECT subject, final, attendance FROM school_results WHERE term_id=? AND member_id=? ORDER BY subject", term["id"], target["id"])
    else:
        for c in many("SELECT id, subject FROM courses WHERE school_id=? AND school_class_id=?", school["id"], target["class_id"]):
            gb = grading.gradebook(c["id"], target["user_id"])
            tot = gb["attendance"]["total"]
            rows.append({"subject": c["subject"], "final": gb["final"], "attendance": round(100 * gb["attendance"]["present"] / tot) if tot else None})
    finals = [r["final"] for r in rows if r["final"] is not None]
    avg = round(sum(finals) / len(finals), 1) if finals else None
    atts = [r["attendance"] for r in rows if r["attendance"] is not None]
    return {"rows": [dict(r) for r in rows], "average": avg, "attendance": round(sum(atts) / len(atts)) if atts else None,
            "passed": avg is not None and avg >= current_app.config["SCHOOL_PASS_PERCENT"], "pass_mark": current_app.config["SCHOOL_PASS_PERCENT"]}


@bp.post("/schools/<int:sid>/terms")
@login_required
def add_term(sid):
    school, _ = S.require_member(sid, g.user["id"], *LEAD)
    S.require_certified(school)
    data = body()
    require(not one("SELECT 1 FROM school_terms WHERE school_id=? AND status='open'", sid), "Close the open term first.", 409)
    a, b = integer(data, "starts_at", "Start", 1), integer(data, "ends_at", "End", 1)
    require(b > a, "The term must end after it starts.")
    name = text(data, "name", "Term name", lo=2, hi=60)
    require(not one("SELECT 1 FROM school_terms WHERE school_id=? AND name=?", sid, name), "That term name is taken.", 409)
    return jsonify(id=run("INSERT INTO school_terms(school_id,name,starts_at,ends_at) VALUES (?,?,?,?)", sid, name, a, b).lastrowid), 201


@bp.get("/schools/<int:sid>/terms")
@login_required
def terms(sid):
    S.require_member(sid, g.user["id"])
    return jsonify(many("SELECT * FROM school_terms WHERE school_id=? ORDER BY starts_at DESC", sid))


@bp.post("/schools/<int:sid>/terms/<int:tid>/close")
@login_required
def close_term(sid, tid):
    """Freeze every student's results for the term. They stop changing and become the report card and the transcript."""
    school, me = S.require_member(sid, g.user["id"], *LEAD)
    S.require_certified(school)
    term = one("SELECT * FROM school_terms WHERE id=? AND school_id=? AND status='open'", tid, sid)
    require(term, "That term is not open.", 409)
    where, args = ("", ()) if me["role"] == "board" else ("AND location_id=?", (me["location_id"],))
    require(me["role"] == "board" or one("SELECT COUNT(*) n FROM school_locations WHERE school_id=? AND active=1", sid)["n"] == 1,
            "With several locations the Board closes the term for the whole school.", 403)
    with tx():
        for st in many(f"SELECT * FROM school_members WHERE school_id=? AND role='student' AND status='active' AND class_id IS NOT NULL {where}", sid, *args):
            for c in many("SELECT id, subject FROM courses WHERE school_id=? AND school_class_id=?", sid, st["class_id"]):
                gb = grading.gradebook(c["id"], st["user_id"])
                tot = gb["attendance"]["total"]
                run("INSERT OR REPLACE INTO school_results(term_id,member_id,course_id,subject,final,attendance) VALUES (?,?,?,?,?,?)",
                    tid, st["id"], c["id"], c["subject"], gb["final"], round(100 * gb["attendance"]["present"] / tot) if tot else None)
        run("UPDATE school_terms SET status='closed', closed_at=? WHERE id=?", now(), tid)
    return jsonify(ok=True)


@bp.post("/schools/<int:sid>/members/<int:mid>/remark")
@login_required
def remark(sid, mid):
    """A class director or one of the student's teachers adds a comment to the term's report card."""
    school, me = S.require_member(sid, g.user["id"], "class_director", "teacher", *LEAD)
    target = one("SELECT * FROM school_members WHERE id=? AND school_id=? AND role='student' AND status='active'", mid, sid)
    require(target, "Student not found.", 404)
    ok = (me["role"] in LEAD and S.reach(me, target)) or one("SELECT 1 FROM school_class_directors WHERE class_id=? AND member_id=?", target["class_id"], me["id"]) \
        or one("SELECT 1 FROM school_teaching WHERE class_id=? AND member_id=?", target["class_id"], me["id"])
    require(ok, "You do not teach or direct this student.", 403)
    data = body()
    term = one("SELECT * FROM school_terms WHERE id=? AND school_id=?", integer(data, "term_id", "Term", 1), sid)
    require(term and term["status"] == "open", "Remarks are written while the term is open.", 409)
    run("INSERT OR REPLACE INTO school_remarks(term_id,member_id,author_id,note,created_at) VALUES (?,?,?,?,?)", term["id"], mid, g.user["id"],
        text(data, "note", "Remark", lo=3, hi=500), now())
    return jsonify(ok=True)


def _log(school, viewer, target, what):
    run("INSERT INTO record_access(school_id,viewer_id,student_member_id,what,at) VALUES (?,?,?,?,?)", school["id"], viewer, target["id"], what, now())


def card(school, target, term_id, via):
    term = one("SELECT * FROM school_terms WHERE id=? AND school_id=?", term_id, school["id"]) if term_id else None
    require(term_id is None or term, "Term not found.", 404)
    out = student_report(school, target, term)
    student = one("""SELECT u.name, c.name AS class FROM school_members m JOIN users u ON u.id=m.user_id LEFT JOIN school_classes c ON c.id=m.class_id WHERE m.id=?""", target["id"])
    out.update(school=school["name"], student=student["name"], class_name=student["class"], term=term["name"] if term else None, closed=bool(term and term["status"] == "closed"),
               remarks=many("""SELECT r.note, u.name AS author FROM school_remarks r JOIN users u ON u.id=r.author_id WHERE r.term_id=? AND r.member_id=?""", term["id"], target["id"]) if term else [])
    return out


@bp.get("/schools/<int:sid>/students/<int:mid>/report")
@login_required
def report(sid, mid):
    from ..core.compat import request
    school = S.get(sid)
    target = one("SELECT * FROM school_members WHERE id=? AND school_id=? AND role='student' AND status='active'", mid, sid)
    require(target, "Student not found.", 404)
    me = S.member_of(sid, g.user["id"])
    guardian = bool(one("SELECT 1 FROM guardianships WHERE student_member_id=? AND guardian_id=? AND status='active'", mid, g.user["id"]))
    how = _may_read(school, me, target, guardian)
    require(how, "You cannot read this student's report.", 403)
    if how != "self":
        _log(school, g.user["id"], target, "report")
    term = request.args.get("term", type=int)
    out = card(school, target, term, how)
    out["can_remark"] = how in ("leader", "class_director") and bool(term) and out["closed"] is False
    out["term_id"] = term
    return jsonify(out)


@bp.get("/schools/<int:sid>/students/<int:mid>/transcript")
@login_required
def transcript(sid, mid):
    school = S.get(sid)
    target = one("SELECT * FROM school_members WHERE id=? AND school_id=? AND role='student'", mid, sid)
    require(target, "Student not found.", 404)
    me = S.member_of(sid, g.user["id"])
    guardian = bool(one("SELECT 1 FROM guardianships WHERE student_member_id=? AND guardian_id=? AND status='active'", mid, g.user["id"]))
    how = _may_read(school, me, target, guardian)
    require(how, "You cannot read this student's transcript.", 403)
    if how != "self":
        _log(school, g.user["id"], target, "transcript")
    out = []
    for t in many("SELECT * FROM school_terms WHERE school_id=? AND status='closed' ORDER BY starts_at", sid):
        rows = many("SELECT subject, final, attendance FROM school_results WHERE term_id=? AND member_id=? ORDER BY subject", t["id"], mid)
        if rows:
            finals = [r["final"] for r in rows if r["final"] is not None]
            out.append({"term": t["name"], "rows": rows, "average": round(sum(finals) / len(finals), 1) if finals else None})
    return jsonify(student=one("SELECT u.name FROM users u JOIN school_members m ON m.user_id=u.id WHERE m.id=?", mid)["name"], school=school["name"], terms=out)


@bp.post("/schools/<int:sid>/rollover")
@login_required
def rollover(sid):
    """Move a class up: students who passed the closed term go to the next class; the rest stay and are listed."""
    school, me = S.require_member(sid, g.user["id"], *LEAD)
    S.require_certified(school)
    data = body()
    src = one("SELECT * FROM school_classes WHERE id=? AND school_id=?", integer(data, "from_class_id", "From class", 1), sid)
    dst = one("SELECT * FROM school_classes WHERE id=? AND school_id=?", integer(data, "to_class_id", "To class", 1), sid)
    require(src and dst and src["id"] != dst["id"], "Choose two different classes.")
    require(src["location_id"] == dst["location_id"], "Both classes must be in the same location.")
    require(me["role"] == "board" or me["location_id"] == src["location_id"], "That class belongs to another location.", 403)
    term = one("SELECT * FROM school_terms WHERE id=? AND school_id=? AND status='closed'", integer(data, "term_id", "Term", 1), sid)
    require(term, "Close the term first, so the promotion is based on frozen results.", 409)
    moved, kept = [], []
    with tx():
        for st in many("SELECT m.*, u.name FROM school_members m JOIN users u ON u.id=m.user_id WHERE m.school_id=? AND m.class_id=? AND m.role='student' AND m.status='active'", sid, src["id"]):
            rows = many("SELECT final FROM school_results WHERE term_id=? AND member_id=? AND final IS NOT NULL", term["id"], st["id"])
            avg = sum(r["final"] for r in rows) / len(rows) if rows else None
            if data.get("everyone") or (avg is not None and avg >= current_app.config["SCHOOL_PASS_PERCENT"]):
                run("UPDATE school_members SET class_id=? WHERE id=?", dst["id"], st["id"]); moved.append(st["name"])
            else:
                kept.append(st["name"])
        S.enrol_class(sid, dst["id"])
    return jsonify(moved=moved, kept=kept)


@bp.get("/schools/<int:sid>/students/<int:mid>/access-log")
@login_required
def access_log(sid, mid):
    """Who looked at this student's marks. The student and school leaders may read it."""
    school = S.get(sid)
    target = one("SELECT * FROM school_members WHERE id=? AND school_id=?", mid, sid)
    require(target, "Student not found.", 404)
    me = S.member_of(sid, g.user["id"])
    require((me and me["user_id"] == target["user_id"]) or (me and me["role"] in LEAD and S.reach(me, target)), "You cannot read this log.", 403)
    return jsonify(many("""SELECT u.name AS viewer, a.what, a.at FROM record_access a JOIN users u ON u.id=a.viewer_id
                           WHERE a.school_id=? AND a.student_member_id=? ORDER BY a.id DESC LIMIT 100""", sid, mid))
