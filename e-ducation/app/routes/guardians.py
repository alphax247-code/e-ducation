"""Guardians (read-only view of a child's school record) and course-completion certificates with a public check page."""
import secrets

from ..core.compat import Blueprint, current_app, g, jsonify

from ..db import many, one, run
from ..errors import require
from ..security import login_required
from ..services import grading, schools as S
from ..validate import body, now, text
from . import school_records as R

bp = Blueprint("guardians", __name__)
MAY_LINK = ("clerk",) + S.LEADERS


@bp.post("/schools/<int:sid>/members/<int:mid>/guardians")
@login_required
def link(sid, mid):
    """A clerk or leader names a guardian by email. Nothing is shared until the guardian accepts."""
    school, me = S.require_member(sid, g.user["id"], *MAY_LINK)
    S.require_certified(school)
    target = one("SELECT * FROM school_members WHERE id=? AND school_id=? AND role='student' AND status='active'", mid, sid)
    require(target and S.reach(me, target), "Student not found in your location.", 404)
    data = body()
    u = one("SELECT id FROM users WHERE email=?", text(data, "email", "Guardian email", lo=5, hi=120).strip().lower())
    require(u, "No account uses that email address. Ask the guardian to sign up first.", 404)
    require(u["id"] != target["user_id"], "A student cannot be their own guardian.")
    row = one("SELECT * FROM guardianships WHERE student_member_id=? AND guardian_id=?", mid, u["id"])
    require(not row or row["status"] == "ended", "This guardian is already linked.", 409)
    rel = text(data, "relation", "Relation", lo=0, hi=40)
    if row:
        run("UPDATE guardianships SET status='pending', relation=?, requested_by=?, created_at=? WHERE id=?", rel, g.user["id"], now(), row["id"])
        gid = row["id"]
    else:
        gid = run("INSERT INTO guardianships(school_id,student_member_id,guardian_id,relation,requested_by,created_at) VALUES (?,?,?,?,?,?)",
                  sid, mid, u["id"], rel, g.user["id"], now()).lastrowid
    return jsonify(id=gid), 201


@bp.get("/my/guardianships")
@login_required
def mine():
    return jsonify(many("""SELECT x.id, x.status, x.relation, s.name AS school, u.name AS student FROM guardianships x
        JOIN schools s ON s.id=x.school_id JOIN school_members m ON m.id=x.student_member_id JOIN users u ON u.id=m.user_id
        WHERE x.guardian_id=? AND x.status!='ended' ORDER BY x.id DESC""", g.user["id"]))


@bp.post("/guardianships/<int:gid>/decide")
@login_required
def decide(gid):
    row = one("SELECT * FROM guardianships WHERE id=? AND guardian_id=? AND status='pending'", gid, g.user["id"])
    require(row, "No pending request found.", 404)
    ok = body().get("decision") == "accept"
    run("UPDATE guardianships SET status=? WHERE id=?", "active" if ok else "ended", gid)
    return jsonify(ok=True)


@bp.post("/guardianships/<int:gid>/end")
@login_required
def end(gid):
    """The guardian may step away at any time; a leader of the student's location may end a link too."""
    row = one("SELECT * FROM guardianships WHERE id=? AND status!='ended'", gid)
    require(row, "Link not found.", 404)
    me = S.member_of(row["school_id"], g.user["id"])
    target = one("SELECT * FROM school_members WHERE id=?", row["student_member_id"])
    require(row["guardian_id"] == g.user["id"] or (me and me["role"] in S.LEADERS and S.reach(me, target)), "Not allowed.", 403)
    run("UPDATE guardianships SET status='ended' WHERE id=?", gid)
    return jsonify(ok=True)


@bp.get("/my/children")
@login_required
def children():
    """Read-only: current marks, attendance and the open term's remarks. Each look is logged."""
    out = []
    for x in many("SELECT * FROM guardianships WHERE guardian_id=? AND status='active'", g.user["id"]):
        school = S.get(x["school_id"])
        target = one("SELECT * FROM school_members WHERE id=? AND status='active' AND role='student'", x["student_member_id"])
        if not target or school["status"] != "certified":
            continue
        term = one("SELECT id FROM school_terms WHERE school_id=? ORDER BY starts_at DESC LIMIT 1", school["id"])
        R._log(school, g.user["id"], target, "guardian view")
        out.append({"guardianship": x["id"], "member_id": target["id"], "school_id": school["id"], **R.card(school, target, term["id"] if term else None, "guardian")})
    return jsonify(out)


# ---- certificates -------------------------------------------------------

def _cert_view(c):
    row = one("""SELECT c.code, c.final, c.issued_at, c.revoked, u.name AS student, k.title, k.subject, t.name AS teacher
                 FROM certificates c JOIN users u ON u.id=c.user_id JOIN courses k ON k.id=c.course_id JOIN users t ON t.id=k.teacher_id WHERE c.code=?""", c)
    return row


@bp.post("/courses/<int:cid>/certificate")
@login_required
def claim(cid):
    """A student who finished a course with a passing final average receives a certificate with a public code."""
    require(one("SELECT 1 FROM enrollments WHERE course_id=? AND user_id=?", cid, g.user["id"]), "You are not enrolled in this course.", 403)
    old = one("SELECT code, revoked FROM certificates WHERE user_id=? AND course_id=?", g.user["id"], cid)
    if old:
        return jsonify(code=old["code"], revoked=bool(old["revoked"]))
    gb = grading.gradebook(cid, g.user["id"])
    done = one("SELECT COUNT(*) n FROM lessons WHERE course_id=? AND status='ended'", cid)["n"]
    require(done and gb["final"] is not None, "Certificates are given after the course has classes and released results.", 409)
    need = current_app.config["SCHOOL_PASS_PERCENT"]
    require(gb["final"] >= need, f"A final average of {need}% or more is needed. Yours is {gb['final']}%.", 409)
    code = secrets.token_urlsafe(9)
    run("INSERT INTO certificates(code,user_id,course_id,final,issued_at) VALUES (?,?,?,?,?)", code, g.user["id"], cid, gb["final"], now())
    return jsonify(code=code, revoked=False), 201


@bp.get("/my/certificates")
@login_required
def my_certs():
    return jsonify(many("""SELECT c.code, c.final, c.issued_at, c.revoked, k.title FROM certificates c JOIN courses k ON k.id=c.course_id
                           WHERE c.user_id=? ORDER BY c.issued_at DESC""", g.user["id"]))


@bp.get("/verify/<code>")
def verify(code):
    """Public: anyone holding the code can check a certificate. It shows name, course, grade and date only."""
    row = _cert_view(code[:40])
    require(row, "No certificate has this code.", 404)
    return jsonify(valid=not row["revoked"], **row)
