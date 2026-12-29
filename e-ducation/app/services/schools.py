"""Schools: who stands where, who may appoint whom, and what each role is allowed to see.

Order of authority (top first), as the school describes it:
  board > director > vice_director > clerk > subject_director > class_director > teacher > student
Board is school-wide. Everyone else belongs to a location (their local coordinators are the director and vice-director).
Reporting lines:
  director -> board                     vice_director -> director             clerk -> vice_director or director
  subject_director -> director (and clerks only for administrative facts)      class_director -> director or vice_director
  teacher -> subject director (per subject), class director (per class), clerk (general work)
  student -> class director
"""
from ..core.compat import current_app

from ..db import many, one, run
from ..errors import require
from ..validate import now
from . import grading

ROLES = ("board", "director", "vice_director", "clerk", "subject_director", "class_director", "teacher", "student")
RANK = {r: i for i, r in enumerate(ROLES)}
LABEL = {"board": "Board", "director": "Director", "vice_director": "Vice-director", "clerk": "Clerk",
         "subject_director": "Subject director", "class_director": "Class director", "teacher": "Teacher", "student": "Student"}
# Who may bring a person in for a role. Teachers and clerks join subject to approval by any higher authority.
APPROVERS = {
    "board": ("board",),
    "director": ("board",),
    "vice_director": ("board", "director"),
    "clerk": ("board", "director", "vice_director"),
    "subject_director": ("board", "director", "vice_director"),
    "class_director": ("board", "director", "vice_director"),
    "teacher": ROLES[:6],
    "student": ROLES[:6],
}
LEADERS = ("board", "director", "vice_director")


def get(school_id):
    row = one("SELECT * FROM schools WHERE id=?", school_id)
    require(row, "School not found.", 404)
    return row


def member_of(school_id, user_id):
    return one("""SELECT m.*, (SELECT name FROM school_locations l WHERE l.id=m.location_id) AS location
                  FROM school_members m WHERE m.school_id=? AND m.user_id=? AND m.status='active'""", school_id, user_id)


def require_member(school_id, user_id, *roles):
    school = get(school_id)
    m = member_of(school_id, user_id)
    require(m, "You are not part of this school.", 403)
    require(not roles or m["role"] in roles, "Your role in this school cannot do that.", 403)
    return school, m


def require_certified(school):
    """Writes need a certified school whose plan is paid up (or inside its trial or grace period)."""
    require(school["status"] == "certified", "The school has not been certified yet.", 409)
    require(plan_state(school) != "expired", "The school's plan has expired. A Board member can renew it on the school page.", 402)


def require_certified_status(school):
    require(school["status"] == "certified", "The school has not been certified yet.", 409)


# ---- the school's plan: a monthly tier chosen by the number of students it expects ----

def tiers():
    return current_app.config["SCHOOL_TIERS"]


def tier_for(students):
    """The smallest tier that holds this many students; schools larger than the top tier must talk to us."""
    for t in tiers():
        if students <= t["max"]:
            return t
    return None


def student_count(school_id):
    return one("SELECT COUNT(*) n FROM school_members WHERE school_id=? AND role='student' AND status='active'", school_id)["n"]


def plan_state(school):
    cfg = current_app.config
    if school["status"] != "certified":
        return "inactive"
    t = now()
    if t <= school["paid_until"]:
        return "active"
    return "grace" if t <= school["paid_until"] + cfg["SCHOOL_GRACE_DAYS"] * 86400 else "expired"


def pick_tier(school):
    """What the next payment buys: enough room for the larger of the expected and the actual number of students."""
    need = max(school["predicted_students"], student_count(school["id"]))
    t = tier_for(need)
    require(t, "Your school is larger than our biggest plan. Contact e-Ducation to agree a plan.", 409)
    return t


def check_capacity(school):
    cap = school["plan_max"] or (tier_for(school["predicted_students"]) or {"max": 0})["max"]
    require(student_count(school["id"]) < cap, f"Your plan covers up to {cap} students. Raise your expected number of students and renew to add more.", 402)


def my_school_ids(user_id):
    return [r["school_id"] for r in many("""SELECT m.school_id FROM school_members m JOIN schools s ON s.id=m.school_id
                                           WHERE m.user_id=? AND m.status='active' AND s.status='certified'""", user_id)]


def can_appoint(approver, role, location_id):
    """A leader outside the target location cannot appoint into it; the board reaches every location."""
    if approver["role"] not in APPROVERS[role]:
        return False
    if approver["role"] == "board" or role in ("board", "director"):
        return approver["role"] == "board" if role in ("board", "director") else True
    return approver["location_id"] == location_id


def reach(m, member):
    """May this member act over the target member? Same location (or board) and a higher rank."""
    if m["role"] == "board":
        return True
    return m["location_id"] == member["location_id"] and RANK[m["role"]] < RANK[member["role"]]


# ---- enrolment of a class's students in the class's courses ----

def enrol_class(school_id, class_id):
    for c in many("SELECT id FROM courses WHERE school_id=? AND school_class_id=?", school_id, class_id):
        run("""INSERT OR IGNORE INTO enrollments SELECT ?, user_id, ? FROM school_members
               WHERE school_id=? AND class_id=? AND role='student' AND status='active'""", c["id"], now(), school_id, class_id)


# ---- reading the school, scoped by role ----

def _student_rows(school_id, where, args, with_grades):
    cfg = current_app.config
    out = []
    for s in many(f"""SELECT m.id, m.user_id, u.name, u.email, u.phone, m.class_id, c.name AS class FROM school_members m
        JOIN users u ON u.id=m.user_id LEFT JOIN school_classes c ON c.id=m.class_id
        WHERE m.school_id=? AND m.role='student' AND m.status='active' {where} ORDER BY c.name, u.name""", school_id, *args):
        finals, att, total = [], 0, 0
        for course in many("SELECT id FROM courses WHERE school_id=? AND school_class_id=?", school_id, s["class_id"]):
            gb = grading.gradebook(course["id"], s["user_id"])
            if gb["final"] is not None:
                finals.append(gb["final"])
            att += gb["attendance"]["present"]; total += gb["attendance"]["total"]
        final = round(sum(finals) / len(finals), 1) if finals else None
        rate = round(100 * att / total) if total else None
        row = {"id": s["id"], "name": s["name"], "class": s["class"], "class_id": s["class_id"],
               "attendance": rate,
               "standing": "unknown" if final is None else "passing" if final >= cfg["SCHOOL_PASS_PERCENT"] else "at_risk",
               "attendance_alert": rate is not None and rate < cfg["SCHOOL_ATTENDANCE_ALERT"]}
        if with_grades:
            row["final"] = final
            row["email"] = s["email"]
        out.append(row)
    return out


def _average(rows, key="final"):
    vals = [r[key] for r in rows if r.get(key) is not None]
    return round(sum(vals) / len(vals), 1) if vals else None


def overview(school, m):
    """What this person is shown. Clerks get administrative facts (who, where, standing, attendance) and no marks."""
    sid, role, loc = school["id"], m["role"], m["location_id"]
    out = {"role": role}
    if role == "student":
        out["courses"] = many("""SELECT c.id, c.title, c.subject FROM courses c WHERE c.school_id=? AND c.school_class_id=?""", sid, m["class_id"])
        for c in out["courses"]:
            c["gradebook"] = grading.gradebook(c["id"], m["user_id"])
        return out
    if role == "teacher":
        out["assignments"] = many("""SELECT t.id, t.course_id, s.name AS subject, c.name AS class, c.id AS class_id FROM school_teaching t
            JOIN school_subjects s ON s.id=t.subject_id JOIN school_classes c ON c.id=t.class_id WHERE t.member_id=?""", m["id"])
        for a in out["assignments"]:
            rows = _student_rows(sid, "AND m.class_id=?", (a["class_id"],), True)
            a["students"] = len(rows); a["average"] = _average(rows)
        return out
    grades = role != "clerk"
    scope, args = ("", ()) if role == "board" else ("AND c.location_id=?", (loc,))
    if role == "class_director":
        mine = [r["class_id"] for r in many("SELECT class_id FROM school_class_directors WHERE member_id=?", m["id"])]
        out["classes"] = []
        for cid in mine:
            rows = _student_rows(sid, "AND m.class_id=?", (cid,), True)
            out["classes"].append({"id": cid, "name": one("SELECT name FROM school_classes WHERE id=?", cid)["name"], "students": rows, "average": _average(rows)})
        return out
    if role == "subject_director":
        subjects = many("SELECT * FROM school_subjects WHERE school_id=? AND director_id=?", sid, m["id"])
        out["subjects"] = []
        for s in subjects:
            teachers = many("""SELECT DISTINCT t.member_id, u.name FROM school_teaching t JOIN school_members x ON x.id=t.member_id
                JOIN users u ON u.id=x.user_id WHERE t.subject_id=?""", s["id"])
            per = []
            for t in many("""SELECT t.*, c.name AS class FROM school_teaching t JOIN school_classes c ON c.id=t.class_id WHERE t.subject_id=?""", s["id"]):
                rows = _student_rows(sid, "AND m.class_id=?", (t["class_id"],), True) if t["course_id"] else []
                per.append({"teacher": next((x["name"] for x in teachers if x["member_id"] == t["member_id"]), ""), "class": t["class"],
                            "students": len(rows), "average": _average(rows),
                            "attendance": _average(rows, "attendance")})
            out["subjects"].append({"id": s["id"], "name": s["name"], "teachers": [x["name"] for x in teachers], "classes": per,
                                    "average": _average(per, "average")})
        return out
    # board, director, vice-director, clerk
    out["classes"] = []
    for c in many(f"SELECT c.*, l.name AS location FROM school_classes c JOIN school_locations l ON l.id=c.location_id WHERE c.school_id=? AND c.active=1 {scope} ORDER BY l.name, c.name", sid, *args):
        rows = _student_rows(sid, "AND m.class_id=?", (c["id"],), grades)
        item = {"id": c["id"], "name": c["name"], "location": c["location"], "students": len(rows),
                "attendance": _average(rows, "attendance"), "at_risk": sum(r["standing"] == "at_risk" for r in rows),
                "attendance_alerts": sum(r["attendance_alert"] for r in rows)}
        if grades:
            item["average"] = _average(rows)
        else:
            item["roster"] = rows
        out["classes"].append(item)
    members = many(f"""SELECT role, COUNT(*) n FROM school_members m WHERE m.school_id=? AND m.status='active'
        {'' if role == 'board' else 'AND m.location_id=?'} GROUP BY role""", sid, *args if role != "board" else ())
    out["people"] = {r["role"]: r["n"] for r in members}
    if grades:
        out["subjects"] = [{"id": s["id"], "name": s["name"], "director": s["director"]} for s in many(
            """SELECT s.id, s.name, u.name AS director FROM school_subjects s LEFT JOIN school_members m ON m.id=s.director_id
               LEFT JOIN users u ON u.id=m.user_id WHERE s.school_id=? ORDER BY s.name""", sid)]
    return out


def chart(school_id):
    """The reporting lines, one entry per active member."""
    rows = many("""SELECT m.id, m.role, m.location_id, m.supervisor_id, m.class_id, u.name, l.name AS location, c.name AS class
        FROM school_members m JOIN users u ON u.id=m.user_id LEFT JOIN school_locations l ON l.id=m.location_id
        LEFT JOIN school_classes c ON c.id=m.class_id WHERE m.school_id=? AND m.status='active' ORDER BY m.role, u.name""", school_id)
    by = {r["id"]: r for r in rows}
    boss = {}
    for loc in many("SELECT id FROM school_locations WHERE school_id=?", school_id):
        boss[loc["id"]] = {"director": next((r["id"] for r in rows if r["role"] == "director" and r["location_id"] == loc["id"]), None),
                           "vice": next((r["id"] for r in rows if r["role"] == "vice_director" and r["location_id"] == loc["id"]), None)}
    for r in rows:
        b = boss.get(r["location_id"], {})
        if r["supervisor_id"] in by:
            r["reports_to"] = [r["supervisor_id"]]
        elif r["role"] in ("board", "student") and r["role"] == "board":
            r["reports_to"] = []
        elif r["role"] == "director":
            r["reports_to"] = [x["id"] for x in rows if x["role"] == "board"][:1]
        elif r["role"] in ("vice_director", "subject_director", "class_director", "clerk"):
            r["reports_to"] = [b.get("director") or b.get("vice")] if (b.get("director") or b.get("vice")) else []
        elif r["role"] == "student":
            r["reports_to"] = [x["member_id"] for x in many("SELECT member_id FROM school_class_directors WHERE class_id=?", r["class_id"])] if r["class_id"] else []
        else:
            r["reports_to"] = []
        if r["role"] == "teacher":
            r["also_reports_to"] = list({s["director_id"] for s in many("""SELECT DISTINCT s.director_id FROM school_teaching t
                JOIN school_subjects s ON s.id=t.subject_id WHERE t.member_id=?""", r["id"]) if s["director_id"]} |
                {d["member_id"] for d in many("""SELECT DISTINCT d.member_id FROM school_teaching t JOIN school_class_directors d
                ON d.class_id=t.class_id WHERE t.member_id=?""", r["id"])})
    return rows
