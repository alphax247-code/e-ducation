"""Schools: enlistment, the organisation chart, appointments and approvals, subjects, classes, teaching and the school's money."""
from ..core.compat import Blueprint, current_app, g, jsonify

from .. import gateway
from ..db import many, one, run, tx
from ..errors import require
from ..security import login_required
from ..services import inform, ledger, schools as S
from ..validate import body, cents, integer, now, text

bp = Blueprint("schools", __name__)
LEAD = S.LEADERS


def _tell(uid, school, what):
    inform.tell(uid, "school", {"school": school["name"], "what": what}, "#/schools")


def _user_by_email(email):
    u = one("SELECT id, name FROM users WHERE email=?", email.strip().lower())
    require(u, "No account uses that email address. Ask the person to sign up first.", 404)
    return u


def _location(school_id, data, m):
    """Location for a new appointment: the board names it; local leaders can only use their own."""
    if m["role"] != "board":
        return m["location_id"]
    loc = integer(data, "location_id", "Location", 1)
    require(one("SELECT 1 FROM school_locations WHERE id=? AND school_id=? AND active=1", loc, school_id), "Choose one of the school's locations.")
    return loc


def _plan(school):
    cur = S.tier_for(school["predicted_students"])
    return {"state": S.plan_state(school), "paid_until": school["paid_until"], "predicted": school["predicted_students"], "students": S.student_count(school["id"]),
            "cap": school["plan_max"] or (cur["max"] if cur else 0), "tier": school["plan_tier"] or (cur["id"] if cur else ""),
            "next_tier": (S.pick_tier(school) if cur else None), "tiers": S.tiers(), "grace_days": current_app.config["SCHOOL_GRACE_DAYS"]}


@bp.get("/schools/<int:sid>/plan")
@login_required
def plan(sid):
    school, _ = S.require_member(sid, g.user["id"], "board", "director")
    return jsonify(_plan(school))


@bp.post("/schools/<int:sid>/plan")
@login_required
def set_expected(sid):
    """The Board states how many students it expects; the next renewal is priced for that tier."""
    school, _ = S.require_member(sid, g.user["id"], "board")
    n = integer(body(), "predicted_students", "Students you expect", 1, 100000)
    run("UPDATE schools SET predicted_students=? WHERE id=?", n, sid)
    return jsonify(_plan(S.get(sid)))


@bp.post("/schools/<int:sid>/plan/pay")
@login_required
def pay_plan(sid):
    from ..services import payments
    from ..validate import phone
    school, _ = S.require_member(sid, g.user["id"], "board", "director")
    S.require_certified_status(school)
    data = body()
    months = integer(data, "months", "Months", 1, 12)
    tier = S.pick_tier(school)
    msisdn = phone(data, "msisdn", "Phone number to charge") if data.get("msisdn") else g.user["phone"]
    typed = text(data, "reference", "Transaction ID", lo=6, hi=60).upper() if gateway.provider().name == "manual" else None
    p = payments.start(g.user, "subscription", 0, tier["mzn_cents"] * months, msisdn, typed, school={"id": sid, "tier": tier["id"], "months": months})
    return jsonify(id=p["id"], status=p["status"], failure=p["failure"], mzn_cents=p["mzn_cents"]), 201


@bp.post("/schools")
@login_required
def enlist():
    """Any signed-in person may apply. The school works only after staff certify it."""
    data = body()
    uid = g.user["id"]
    with tx():
        sid = run("""INSERT INTO schools(name,kind,country,registration_no,authority,contact_email,contact_phone,notes,created_by,created_at)
                     VALUES (?,?,?,?,?,?,?,?,?,?)""", text(data, "name", "School name", lo=3, hi=160), text(data, "kind", "Kind of school", lo=0, hi=60),
                  text(data, "country", "Country", lo=2, hi=60), text(data, "registration_no", "Registration or licence number", lo=3, hi=80),
                  text(data, "authority", "Authority that certified the school", lo=3, hi=160), text(data, "contact_email", "School email", lo=5, hi=120),
                  text(data, "contact_phone", "School phone", lo=6, hi=30), text(data, "notes", "Anything else we should know", lo=0, hi=1500),
                  uid, now()).lastrowid
        run("UPDATE schools SET predicted_students=? WHERE id=?", integer(data, "predicted_students", "Students you expect", 1, 100000), sid)
        # The applicant is the first Board member; the first location is created with the school.
        run("INSERT INTO school_members(school_id,user_id,role,status,requested_by,decided_by,decided_at,created_at) VALUES (?,?,'board','active',?,?,?,?)",
            sid, uid, uid, uid, now(), now())
        run("INSERT INTO school_locations(school_id,name) VALUES (?,?)", sid, text(data, "location", "First location", lo=2, hi=80))
    return jsonify(id=sid), 201


@bp.get("/my/schools")
@login_required
def mine():
    uid = g.user["id"]
    rows = many("""SELECT m.id AS member_id, m.role, m.status, m.requested_by, s.id, s.name, s.status AS school_status
        FROM school_members m JOIN schools s ON s.id=m.school_id WHERE m.user_id=? AND m.status IN ('active','pending') ORDER BY s.name""", uid)
    for r in rows:
        r["invited"] = r["status"] == "pending" and r["requested_by"] != uid
    return jsonify(rows)


@bp.get("/schools/<int:sid>")
@login_required
def detail(sid):
    school, m = S.require_member(sid, g.user["id"])
    out = {"school": {k: school[k] for k in ("id", "name", "kind", "country", "status", "library_pays", "decision_note")}, "me": m,
           "plan": _plan(school),
           "locations": many("SELECT id,name,address,active FROM school_locations WHERE school_id=?", sid),
           "subjects": many("""SELECT s.id, s.name, s.director_id FROM school_subjects s WHERE s.school_id=? ORDER BY s.name""", sid),
           "classes": many("""SELECT c.id, c.name, c.location_id FROM school_classes c WHERE c.school_id=? AND c.active=1 ORDER BY c.name""", sid),
           "chart": S.chart(sid) if m["role"] != "student" else [],
           "overview": S.overview(school, m) if school["status"] == "certified" else {"role": m["role"]}}
    if m["role"] in LEAD + ("clerk",):
        out["requests"] = [r for r in many("""SELECT m.id, m.role, m.location_id, u.name, u.email, m.requested_by FROM school_members m
            JOIN users u ON u.id=m.user_id WHERE m.school_id=? AND m.status='pending' AND m.requested_by=m.user_id""", sid)
            if S.can_appoint(m, r["role"], r["location_id"])]
        out["invited"] = many("""SELECT m.id, m.role, u.name FROM school_members m JOIN users u ON u.id=m.user_id
                                 WHERE m.school_id=? AND m.status='pending' AND m.requested_by!=m.user_id""", sid)
    if m["role"] in LEAD:
        out["balance"] = ledger.balance(ledger.school(sid))
        out["payouts"] = many("SELECT * FROM school_payouts WHERE school_id=? ORDER BY id DESC LIMIT 20", sid)
    if m["role"] in LEAD + ("clerk", "subject_director", "class_director"):
        out["teaching"] = many("""SELECT t.id, t.course_id, t.member_id, u.name AS teacher, s.name AS subject, c.name AS class FROM school_teaching t
            JOIN school_members x ON x.id=t.member_id JOIN users u ON u.id=x.user_id JOIN school_subjects s ON s.id=t.subject_id
            JOIN school_classes c ON c.id=t.class_id WHERE t.school_id=?""", sid)
    return jsonify(out)


@bp.post("/schools/<int:sid>/locations")
@login_required
def add_location(sid):
    school, m = S.require_member(sid, g.user["id"], "board")
    data = body()
    lid = run("INSERT INTO school_locations(school_id,name,address) VALUES (?,?,?)", sid, text(data, "name", "Location name", lo=2, hi=80),
              text(data, "address", "Address", lo=0, hi=200)).lastrowid
    return jsonify(id=lid), 201


@bp.post("/schools/<int:sid>/subjects")
@login_required
def add_subject(sid):
    school, _ = S.require_member(sid, g.user["id"], *LEAD)
    S.require_certified(school)
    name = text(body(), "name", "Subject", lo=2, hi=80)
    require(not one("SELECT 1 FROM school_subjects WHERE school_id=? AND name=?", sid, name), "That subject already exists.", 409)
    return jsonify(id=run("INSERT INTO school_subjects(school_id,name) VALUES (?,?)", sid, name).lastrowid), 201


@bp.post("/schools/<int:sid>/subjects/<int:sub>/director")
@login_required
def subject_director(sid, sub):
    S.require_member(sid, g.user["id"], *LEAD)
    require(one("SELECT 1 FROM school_subjects WHERE id=? AND school_id=?", sub, sid), "Subject not found.", 404)
    mid = integer(body(), "member_id", "Person", 1)
    require(one("SELECT 1 FROM school_members WHERE id=? AND school_id=? AND role='subject_director' AND status='active'", mid, sid),
            "Choose an active subject director.")
    run("UPDATE school_subjects SET director_id=? WHERE id=?", mid, sub)
    return jsonify(ok=True)


@bp.post("/schools/<int:sid>/classes")
@login_required
def add_class(sid):
    school, m = S.require_member(sid, g.user["id"], *LEAD)
    S.require_certified(school)
    data = body()
    loc = _location(sid, data, m)
    name = text(data, "name", "Class name", lo=1, hi=60)
    require(not one("SELECT 1 FROM school_classes WHERE school_id=? AND location_id=? AND name=?", sid, loc, name), "That class already exists here.", 409)
    return jsonify(id=run("INSERT INTO school_classes(school_id,location_id,name) VALUES (?,?,?)", sid, loc, name).lastrowid), 201


@bp.post("/schools/<int:sid>/classes/<int:cid>/directors")
@login_required
def class_directors(sid, cid):
    _, m = S.require_member(sid, g.user["id"], *LEAD)
    cls = one("SELECT * FROM school_classes WHERE id=? AND school_id=?", cid, sid)
    require(cls, "Class not found.", 404)
    require(m["role"] == "board" or m["location_id"] == cls["location_id"], "That class belongs to another location.", 403)
    data = body()
    mid = integer(data, "member_id", "Person", 1)
    d = one("SELECT * FROM school_members WHERE id=? AND school_id=? AND role='class_director' AND status='active' AND location_id=?", mid, sid, cls["location_id"])
    require(d, "Choose an active class director of this location.")
    if data.get("remove"):
        run("DELETE FROM school_class_directors WHERE class_id=? AND member_id=?", cid, mid)
    else:
        run("INSERT OR IGNORE INTO school_class_directors VALUES (?,?)", cid, mid)
    return jsonify(ok=True)


# ---- people ----

def _add(school, actor, user, role, location, requested_by):
    S.require_certified(school)
    old = one("SELECT * FROM school_members WHERE school_id=? AND user_id=?", school["id"], user)
    require(not old or old["status"] in ("left", "rejected"), "This person already has a place or a pending request here.", 409)
    if role in ("board",):
        location = None
    if old:
        run("""UPDATE school_members SET role=?, location_id=?, status='pending', requested_by=?, class_id=NULL, supervisor_id=NULL,
               decided_by=NULL, decided_at=NULL, created_at=? WHERE id=?""", role, location, requested_by, now(), old["id"])
        return old["id"]
    return run("INSERT INTO school_members(school_id,user_id,role,location_id,status,requested_by,created_at) VALUES (?,?,?,?,'pending',?,?)",
               school["id"], user, role, location, requested_by, now()).lastrowid


@bp.post("/schools/<int:sid>/join")
@login_required
def join(sid):
    """A person asks for a place. Teachers, clerks and students wait for someone of higher authority."""
    school = S.get(sid)
    data = body()
    role = data.get("role")
    require(role in ("teacher", "clerk", "student"), "You can ask to join as a teacher, clerk or student.")
    loc = integer(data, "location_id", "Location", 1)
    require(one("SELECT 1 FROM school_locations WHERE id=? AND school_id=? AND active=1", loc, sid), "Choose one of the school's locations.")
    with tx():
        mid = _add(school, None, g.user["id"], role, loc, g.user["id"])
        for a in many("SELECT user_id, role, location_id FROM school_members WHERE school_id=? AND status='active'", sid):
            if S.can_appoint(a, role, loc):
                _tell(a["user_id"], school, f"{g.user['name']} asks to join as {S.LABEL[role]}")
    return jsonify(id=mid), 201


@bp.post("/schools/<int:sid>/appoint")
@login_required
def appoint(sid):
    """Someone in authority names a person for a role. The person must accept."""
    school, m = S.require_member(sid, g.user["id"])
    data = body()
    role = data.get("role")
    require(role in S.ROLES, "Choose a role.")
    loc = _location(sid, data, m) if role != "board" else None
    require(S.can_appoint(m, role, loc), "Your role cannot appoint this role here.", 403)
    user = _user_by_email(text(data, "email", "Email", lo=5, hi=120))
    with tx():
        mid = _add(school, m, user["id"], role, loc, g.user["id"])
        _tell(user["id"], school, f"You are invited as {S.LABEL[role]}")
    return jsonify(id=mid), 201


@bp.post("/schools/<int:sid>/members/<int:mid>/decide")
@login_required
def decide(sid, mid):
    """Approve or refuse a request (an authority does this) or an invitation (the invited person does this)."""
    school, me = S.get(sid), S.member_of(sid, g.user["id"])
    target = one("SELECT * FROM school_members WHERE id=? AND school_id=? AND status='pending'", mid, sid)
    require(target, "That request is closed.", 404)
    approve = body().get("decision") == "approve"
    if approve and target["role"] == "student":
        S.require_certified(school)
        S.check_capacity(school)
    if target["requested_by"] == target["user_id"]:
        require(me and S.can_appoint(me, target["role"], target["location_id"]), "Someone of higher authority must decide this.", 403)
    else:
        require(target["user_id"] == g.user["id"], "The invited person decides this.", 403)
    with tx():
        run("UPDATE school_members SET status=?, decided_by=?, decided_at=? WHERE id=?", "active" if approve else "rejected", g.user["id"], now(), mid)
        if approve and target["role"] == "board":
            run("UPDATE school_members SET location_id=NULL WHERE id=?", mid)
        if target["requested_by"] == target["user_id"]:
            _tell(target["user_id"], school, ("You were accepted as " if approve else "Your request was declined: ") + S.LABEL[target["role"]])
    return jsonify(ok=True)


@bp.post("/schools/<int:sid>/members/<int:mid>")
@login_required
def update_member(sid, mid):
    """Place a person: a student's class, a clerk or teacher's supervising clerk."""
    school, me = S.require_member(sid, g.user["id"], *LEAD, "clerk")
    S.require_certified(school)
    target = one("SELECT * FROM school_members WHERE id=? AND school_id=? AND status='active'", mid, sid)
    require(target and S.reach(me, target), "You cannot manage this person.", 403)
    data = body()
    with tx():
        if "class_id" in data and target["role"] == "student":
            cid = integer(data, "class_id", "Class", 1)
            require(one("SELECT 1 FROM school_classes WHERE id=? AND school_id=? AND location_id=?", cid, sid, target["location_id"]), "Choose a class of this person's location.")
            run("UPDATE school_members SET class_id=? WHERE id=?", cid, mid)
            S.enrol_class(sid, cid)
        if "supervisor_id" in data:
            sup = integer(data, "supervisor_id", "Supervisor", 1)
            require(one("""SELECT 1 FROM school_members WHERE id=? AND school_id=? AND status='active' AND location_id=? AND role IN
                ('director','vice_director','clerk')""", sup, sid, target["location_id"]), "Choose a director, vice-director or clerk of this location.")
            run("UPDATE school_members SET supervisor_id=? WHERE id=?", sup, mid)
    return jsonify(ok=True)


@bp.post("/schools/<int:sid>/members/<int:mid>/end")
@login_required
def end_member(sid, mid):
    school, me = S.require_member(sid, g.user["id"])
    target = one("SELECT * FROM school_members WHERE id=? AND school_id=? AND status='active'", mid, sid)
    require(target, "Member not found.", 404)
    own = target["user_id"] == g.user["id"]
    require(own or S.reach(me, target), "You cannot remove this person.", 403)
    if target["role"] == "board":
        require(one("SELECT COUNT(*) n FROM school_members WHERE school_id=? AND role='board' AND status='active'", sid)["n"] > 1, "A school needs at least one Board member.", 409)
    with tx():
        run("UPDATE school_members SET status='left', decided_by=?, decided_at=? WHERE id=?", g.user["id"], now(), mid)
        run("DELETE FROM school_class_directors WHERE member_id=?", mid)
        run("UPDATE school_subjects SET director_id=NULL WHERE director_id=?", mid)
        run("DELETE FROM school_teaching WHERE member_id=? AND course_id IS NULL", mid)
    return jsonify(ok=True)


# ---- teaching and courses ----

@bp.post("/schools/<int:sid>/teaching")
@login_required
def assign_teaching(sid):
    """Put a teacher on a subject for a class. Directors, vice-directors or that subject's director may do it."""
    school, me = S.require_member(sid, g.user["id"], *LEAD, "subject_director")
    S.require_certified(school)
    data = body()
    t = one("SELECT * FROM school_members WHERE id=? AND school_id=? AND role='teacher' AND status='active'", integer(data, "member_id", "Teacher", 1), sid)
    sub = one("SELECT * FROM school_subjects WHERE id=? AND school_id=?", integer(data, "subject_id", "Subject", 1), sid)
    cls = one("SELECT * FROM school_classes WHERE id=? AND school_id=?", integer(data, "class_id", "Class", 1), sid)
    require(t and sub and cls, "Choose a teacher, a subject and a class.")
    require(t["location_id"] == cls["location_id"], "The teacher and the class must be in the same location.")
    if me["role"] == "subject_director":
        require(sub["director_id"] == me["id"], "You direct other subjects.", 403)
    elif me["role"] != "board":
        require(me["location_id"] == cls["location_id"], "That class belongs to another location.", 403)
    require(not one("SELECT 1 FROM school_teaching WHERE member_id=? AND subject_id=? AND class_id=?", t["id"], sub["id"], cls["id"]), "Already assigned.", 409)
    return jsonify(id=run("INSERT INTO school_teaching(school_id,member_id,subject_id,class_id) VALUES (?,?,?,?)", sid, t["id"], sub["id"], cls["id"]).lastrowid), 201


@bp.post("/schools/<int:sid>/teaching/<int:tid>/course")
@login_required
def open_course(sid, tid):
    """The assigned teacher opens the course for that class. No credits are charged inside a school."""
    school, me = S.require_member(sid, g.user["id"], "teacher")
    S.require_certified(school)
    a = one("""SELECT t.*, s.name AS subject FROM school_teaching t JOIN school_subjects s ON s.id=t.subject_id WHERE t.id=? AND t.school_id=? AND t.member_id=?""", tid, sid, me["id"])
    require(a, "This is not one of your assignments.", 404)
    require(not a["course_id"], "The course is already open.", 409)
    data = body()
    category = data.get("category")
    require(category in current_app.config["CATEGORIES"], "Choose a category from the list.")
    size = one("SELECT COUNT(*) n FROM school_members WHERE school_id=? AND class_id=? AND role='student' AND status='active'", sid, a["class_id"])["n"]
    with tx():
        cid = run("""INSERT INTO courses(teacher_id,title,subject,category,level,language,description,experience,syllabus,price_cents,capacity,created_at,
                     school_id,school_class_id,school_subject_id) VALUES (?,?,?,?,?,?,?,?,?,0,?,?,?,?,?)""",
                  g.user["id"], text(data, "title", lo=3, hi=120), a["subject"], category, text(data, "level", hi=40), text(data, "language", hi=40),
                  text(data, "description", lo=20, hi=3000), "Teacher at " + school["name"], text(data, "syllabus", lo=20, hi=5000),
                  max(1, min(size, current_app.config["MAX_ROOM_STUDENTS"])), now(), sid, a["class_id"], a["subject_id"]).lastrowid
        run("UPDATE school_teaching SET course_id=? WHERE id=?", cid, tid)
        S.enrol_class(sid, a["class_id"])
    return jsonify(id=cid), 201


# ---- the school's money and library settings ----

@bp.post("/schools/<int:sid>/settings")
@login_required
def settings(sid):
    S.require_member(sid, g.user["id"], "board")
    run("UPDATE schools SET library_pays=? WHERE id=?", 1 if body().get("library_pays") else 0, sid)
    return jsonify(ok=True)


@bp.post("/schools/<int:sid>/payouts")
@login_required
def request_payout(sid):
    school, _ = S.require_member(sid, g.user["id"], "board", "director")
    S.require_certified(school)
    data = body()
    amount = cents(data, "credits", "Credits", lo=current_app.config["MIN_PAYOUT_CENTS"])
    with tx():
        ledger.move("school_payout", "School payout requested", ledger.school(sid), ledger.school_payout(sid), amount)
        pid = run("INSERT INTO school_payouts(school_id,credits_cents,mzn_cents,destination,requested_by,created_at) VALUES (?,?,?,?,?,?)",
                  sid, amount, ledger.credits_to_mzn(amount), text(data, "destination", "Where to pay", lo=6, hi=200), g.user["id"], now()).lastrowid
    return jsonify(id=pid), 201


@bp.post("/schools/<int:sid>/library/<int:item>/price")
@login_required
def library_price(sid, item):
    """The price the school charges people outside it. Its own members always read it free."""
    school, _ = S.require_member(sid, g.user["id"], *LEAD)
    S.require_certified(school)
    row = one("SELECT * FROM library_items WHERE id=? AND school_id=? AND removed=0", item, sid)
    require(row, "That is not one of your school's works.", 404)
    require(row["rights_class"] == "original", "Only the school's own work can be sold. Works by other authors stay free.", 403)
    price = round(float(body().get("price") or 0) * 100)
    if price:
        from ..services import rights
        rights.check_price(price)
    run("UPDATE library_items SET price_cents=?, pricing=? WHERE id=?", price, "approved" if price else "none", item)
    return jsonify(ok=True)


@bp.get("/schools/directory")
@login_required
def directory():
    """Certified schools a person can ask to join."""
    rows = many("SELECT id, name, kind, country FROM schools WHERE status='certified' ORDER BY name")
    for r in rows:
        r["locations"] = many("SELECT id, name FROM school_locations WHERE school_id=? AND active=1", r["id"])
    return jsonify(rows)


@bp.get("/schools/<int:sid>/library")
@login_required
def school_library(sid):
    S.require_member(sid, g.user["id"])
    return jsonify(many("""SELECT i.id, i.title, i.subject, i.collection, i.rights_class, i.price_cents, i.pricing, u.name AS uploader FROM library_items i
        JOIN users u ON u.id=i.uploader_id WHERE i.school_id=? AND i.removed=0 ORDER BY i.id DESC""", sid))


@bp.get("/schools/<int:sid>/students")
@login_required
def students(sid):
    """The students this person may place or see: names only. Marks stay in the scoped overview."""
    school, m = S.require_member(sid, g.user["id"], *LEAD, "clerk")
    where, args = ("", ()) if m["role"] == "board" else ("AND m.location_id=?", (m["location_id"],))
    return jsonify(many(f"""SELECT m.id, u.name FROM school_members m JOIN users u ON u.id=m.user_id
        WHERE m.school_id=? AND m.role='student' AND m.status='active' {where} ORDER BY u.name""", sid, *args))
