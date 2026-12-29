import pytest

from app.services import ledger
from conftest import User
from test_money_v4 import bal, db, give, one_row

PDF = b"%PDF-1.4 "


@pytest.fixture
def world(app, make, staff):
    """A certified school with one location, a Board founder and a full set of people."""
    w = type("W", (), {})()
    w.app, w.staff = app, staff("support")
    w.board = make("board@x.test", "Bea Board")
    w.sid = w.board.post("/schools", {"name": "Escola Nova", "kind": "Secondary", "country": "Mozambique", "registration_no": "REG-123",
                                      "authority": "Ministry of Education", "contact_email": "info@escola.test", "contact_phone": "+258841000000",
                                      "location": "Maputo", "predicted_students": 80}).json["id"]
    w.loc = w.board.get(f"/schools/{w.sid}").json["locations"][0]["id"]
    assert w.staff.post(f"/staff/schools/{w.sid}", {"decision": "certify"}).status_code == 200

    def person(email, role, boss=None, loc=None):
        u = make(email, email.split("@")[0].title())
        r = (boss or w.board).post(f"/schools/{w.sid}/appoint", {"email": email, "role": role, "location_id": loc or w.loc})
        assert r.status_code == 201, r.json
        assert u.post(f"/schools/{w.sid}/members/{r.json['id']}/decide", {"decision": "approve"}).status_code == 200
        u.mid = r.json["id"]
        return u
    w.person = person
    return w


def test_uncertified_school_cannot_operate(app, make, staff):
    b = make("b@x.test")
    r0 = b.post("/schools", {"name": "Pending School", "registration_no": "REG-1", "authority": "Ministry", "contact_email": "a@b.test",
                              "contact_phone": "+258841000001", "country": "Mozambique", "location": "Beira", "predicted_students": 50})
    assert r0.status_code == 201, r0.json
    sid = r0.json["id"]
    assert b.post(f"/schools/{sid}/subjects", {"name": "Maths"}).status_code == 409
    assert b.get(f"/schools/{sid}").json["school"]["status"] == "pending"
    s = staff("support")
    assert s.post(f"/staff/schools/{sid}", {"decision": "reject"}).status_code == 400     # a reason is required
    assert s.post(f"/staff/schools/{sid}", {"decision": "reject", "note": "Licence not found"}).status_code == 200
    assert b.post(f"/schools/{sid}/subjects", {"name": "Maths"}).status_code == 409


def test_appointment_and_approval_rules(world):
    w = world
    d = w.person("dir@x.test", "director")
    v = w.person("vice@x.test", "vice_director", d)
    assert d.post(f"/schools/{w.sid}/appoint", {"email": "x@x.test", "role": "director"}).status_code in (403, 404)   # only the board names directors
    assert v.post(f"/schools/{w.sid}/appoint", {"email": "dir@x.test", "role": "vice_director"}).status_code == 403
    c = w.person("clerk@x.test", "clerk", v)
    # a teacher asks to join; the clerk (higher than teacher) may approve, a student may not
    t = w.person("t0@x.test", "teacher", d)
    stu = w.person("s0@x.test", "student", c)
    new = User(w.app, "newt@x.test", "New Teacher")
    mid = new.post(f"/schools/{w.sid}/join", {"role": "teacher", "location_id": w.loc}).json["id"]
    assert new.post(f"/schools/{w.sid}/members/{mid}/decide", {"decision": "approve"}).status_code == 403      # cannot approve yourself
    assert stu.post(f"/schools/{w.sid}/members/{mid}/decide", {"decision": "approve"}).status_code == 403
    assert t.post(f"/schools/{w.sid}/members/{mid}/decide", {"decision": "approve"}).status_code == 403
    assert c.post(f"/schools/{w.sid}/members/{mid}/decide", {"decision": "approve"}).status_code == 200
    # a clerk asking to join needs a director level approval
    cl = User(w.app, "newc@x.test", "New Clerk")
    cm = cl.post(f"/schools/{w.sid}/join", {"role": "clerk", "location_id": w.loc}).json["id"]
    assert c.post(f"/schools/{w.sid}/members/{cm}/decide", {"decision": "approve"}).status_code == 403
    assert v.post(f"/schools/{w.sid}/members/{cm}/decide", {"decision": "approve"}).status_code == 200
    assert cl.get(f"/schools/{w.sid}").json["me"]["role"] == "clerk"


def test_location_boundaries(world):
    w = world
    loc2 = w.board.post(f"/schools/{w.sid}/locations", {"name": "Beira"}).json["id"]
    d1 = w.person("d1@x.test", "director")
    w.person("d2@x.test", "director", loc=loc2)
    r = d1.post(f"/schools/{w.sid}/appoint", {"email": "someone@x.test", "role": "clerk", "location_id": loc2})
    assert r.status_code in (201, 404)       # a local leader's location is always their own, whatever was sent
    if r.status_code == 201:
        row = one_row(w.app, "SELECT location_id FROM school_members WHERE id=?", r.json["id"])
        assert row["location_id"] == w.loc
    assert d1.post(f"/schools/{w.sid}/classes", {"name": "10A"}).status_code == 201


def build_teaching(w):
    d = w.person("dir@x.test", "director")
    t = w.person("teach@x.test", "teacher", d)
    s1, s2 = w.person("st1@x.test", "student", d), w.person("st2@x.test", "student", d)
    sd = w.person("sd@x.test", "subject_director", d)
    cd = w.person("cd@x.test", "class_director", d)
    cid = d.post(f"/schools/{w.sid}/classes", {"name": "10A"}).json["id"]
    sub = d.post(f"/schools/{w.sid}/subjects", {"name": "Physics"}).json["id"]
    assert d.post(f"/schools/{w.sid}/subjects/{sub}/director", {"member_id": sd.mid}).status_code == 200
    assert d.post(f"/schools/{w.sid}/classes/{cid}/directors", {"member_id": cd.mid}).status_code == 200
    for s in (s1, s2):
        assert d.post(f"/schools/{w.sid}/members/{s.mid}", {"class_id": cid}).status_code == 200
    # the subject director assigns, but not for someone else's subject
    other = d.post(f"/schools/{w.sid}/subjects", {"name": "Chemistry"}).json["id"]
    assert sd.post(f"/schools/{w.sid}/teaching", {"member_id": t.mid, "subject_id": other, "class_id": cid}).status_code == 403
    tid = sd.post(f"/schools/{w.sid}/teaching", {"member_id": t.mid, "subject_id": sub, "class_id": cid}).json["id"]
    return d, t, s1, s2, sd, cd, cid, tid


COURSE = {"title": "Physics 10A", "category": "Sciences", "level": "Grade 10", "language": "Portuguese",
          "description": "Mechanics and waves for grade ten students.", "syllabus": "Term one: kinematics. Term two: forces. Term three: waves."}


def test_school_course_is_private_free_and_needs_no_subscription(world, make):
    w = world
    d, t, s1, s2, sd, cd, cid, tid = build_teaching(w)
    cat = w.app.config["CATEGORIES"][0]
    r = t.post(f"/schools/{w.sid}/teaching/{tid}/course", {**COURSE, "category": cat})
    assert r.status_code == 201, r.json
    course = r.json["id"]
    assert [x["id"] for x in s1.get("/my/courses").json["learning"]] == [course]
    outsider = make("out@x.test")
    assert all(c["id"] != course for c in outsider.get("/courses").json)
    assert outsider.post(f"/courses/{course}/enroll").status_code == 403
    assert outsider.get(f"/courses/{course}").status_code == 404
    import time
    lesson = t.post(f"/courses/{course}/lessons", {"title": "Motion", "starts_at": int(time.time()) + 86400, "duration_min": 45})
    assert lesson.status_code == 201, lesson.json            # no teacher subscription needed
    assert s1.post(f"/lessons/{lesson.json['id']}/book").status_code == 201
    assert outsider.post(f"/lessons/{lesson.json['id']}/book").status_code == 403
    assert s1.me()["wallet"] == 0                            # nothing charged inside the school


def test_views_are_scoped_by_role(world):
    w = world
    d, t, s1, s2, sd, cd, cid, tid = build_teaching(w)
    t.post(f"/schools/{w.sid}/teaching/{tid}/course", {**COURSE, "category": w.app.config["CATEGORIES"][0]})
    clerk = w.person("clerk@x.test", "clerk", d)
    ov = clerk.get(f"/schools/{w.sid}").json["overview"]
    assert "average" not in ov["classes"][0] and len(ov["classes"][0]["roster"]) == 2      # administrative facts only
    assert all("final" not in r and "email" not in r for r in ov["classes"][0]["roster"])
    assert "average" in d.get(f"/schools/{w.sid}").json["overview"]["classes"][0]
    assert cd.get(f"/schools/{w.sid}").json["overview"]["classes"][0]["students"][0]["name"]
    sdv = sd.get(f"/schools/{w.sid}").json["overview"]
    assert sdv["subjects"][0]["name"] == "Physics" and sdv["subjects"][0]["classes"][0]["teacher"] == "Teach"
    assert t.get(f"/schools/{w.sid}").json["overview"]["assignments"][0]["students"] == 2
    assert "courses" in s1.get(f"/schools/{w.sid}").json["overview"]
    chart = d.get(f"/schools/{w.sid}").json["chart"]
    teacher = next(r for r in chart if r["role"] == "teacher")
    assert set(teacher["also_reports_to"]) == {sd.mid, cd.mid}
    assert make_none(s1.get(f"/schools/{w.sid}").json["chart"])


def make_none(x):
    return x == []


def test_school_library_free_inside_charged_outside(world, make):
    w = world
    d, t, s1, s2, sd, cd, cid, tid = build_teaching(w)
    up = lambda u, **f: u.upload("/library", {"collection": "original", "title": "School handbook", "year": 2026, "category": "Sciences",
                                              "subject": "Physics", "declare": "yes", "school_id": w.sid, **f}, "h.pdf", PDF + b"1")
    assert up(s1).status_code == 403                      # students do not add to the school library
    item = up(t).json["id"]
    outsider = make("o@x.test")
    assert s1.get(f"/library/{item}/download").status_code == 200       # members read it free
    assert outsider.get(f"/library/{item}").status_code == 404           # hidden from outsiders until priced
    assert t.post(f"/library/{item}/price", {"price": 5}).status_code == 403   # the school sets it, not the uploader
    assert t.post(f"/schools/{w.sid}/library/{item}/price", {"price": 5}).status_code == 403
    assert d.post(f"/schools/{w.sid}/library/{item}/price", {"price": 20}).status_code == 200
    assert outsider.get(f"/library/{item}/download").status_code == 402
    outsider.buy(30)
    assert outsider.post(f"/library/{item}/buy").status_code == 200
    assert bal(w.app, ledger.school(w.sid)) == 1800 and bal(w.app, ledger.earnings(t.id)) == 0
    assert d.get(f"/schools/{w.sid}").json["balance"] == 1800
    # school payout, decided by management
    m = w.staff.__class__(w.app, "mg@x.test", "Mg", "management")
    p = d.post(f"/schools/{w.sid}/payouts", {"credits": 10, "destination": "+258841111111"})
    assert p.status_code == 201, p.json
    assert m.post(f"/staff/schools/payouts/{p.json['id']}", {"decision": "paid"}).status_code == 200
    assert bal(w.app, ledger.school(w.sid)) == 800
    assert s1.post(f"/schools/{w.sid}/payouts", {"credits": 10, "destination": "+258841111111"}).status_code == 403


def test_third_party_book_in_school_library_stays_free_and_internal(world, make):
    w = world
    d, t, *_ = build_teaching(w)
    r = t.upload("/library", {"collection": "publication", "title": "Froid", "author": "S. Froid", "year": 1900, "category": "Sciences",
                              "subject": "Psychology", "rights": "public_domain", "declare": "yes", "school_id": w.sid}, "f.pdf", PDF + b"9")
    item = r.json["id"]
    assert d.post(f"/schools/{w.sid}/library/{item}/price", {"price": 5}).status_code == 403
    assert make("o@x.test").get(f"/library/{item}").status_code == 404


def test_library_pays_uses_school_balance(world, make):
    w = world
    d, t, s1, *_ = build_teaching(w)
    author = make("a@x.test")
    r = author.upload("/library", {"collection": "original", "title": "Notes", "year": 2026, "category": "Sciences", "subject": "Optics", "declare": "yes"}, "n.pdf", PDF + b"5")
    item = r.json["id"]
    author.post(f"/library/{item}/price", {"price": 10})
    w.staff.post(f"/staff/rights/{w.staff.get('/staff/rights').json['reviews'][0]['id']}", {"decision": "approve"})
    assert s1.post(f"/library/{item}/buy").status_code == 402            # the student's own wallet is empty
    give(w.app, d.id, 0)
    with w.app.app_context():
        ledger.move("test", "seed", ledger.EXTERNAL, ledger.school(w.sid), 2000)
    assert w.board.post(f"/schools/{w.sid}/settings", {"library_pays": True}).status_code == 200
    assert s1.post(f"/library/{item}/buy").status_code == 200
    assert bal(w.app, ledger.school(w.sid)) == 1000 and s1.me()["wallet"] == 0
    assert bal(w.app, ledger.earnings(author.id)) == 900


def test_leaving_and_last_board_member(world):
    w = world
    d, t, *_ = build_teaching(w)
    me = w.board.get(f"/schools/{w.sid}").json["me"]["id"]
    assert w.board.post(f"/schools/{w.sid}/members/{me}/end").status_code == 409
    assert t.post(f"/schools/{w.sid}/members/{t.mid}/end").status_code == 200
    assert t.post(f"/schools/{w.sid}/teaching/1/course", COURSE).status_code == 403


# ---- plans ----

def test_tier_follows_expected_students_and_caps_enrolment(world):
    w = world
    plan = w.board.get(f"/schools/{w.sid}/plan").json
    assert plan["tier"] == "small" and plan["cap"] == 100 and plan["state"] == "active"      # 80 expected -> the 100-student tier
    assert w.board.post(f"/schools/{w.sid}/plan", {"predicted_students": 250}).json["next_tier"]["id"] == "medium"
    assert w.board.post(f"/schools/{w.sid}/plan", {"predicted_students": 20000}).status_code == 200
    assert w.board.get(f"/schools/{w.sid}/plan").json["next_tier"] is None                  # bigger than the top tier: talk to us
    assert w.board.post(f"/schools/{w.sid}/plan/pay", {"months": 1}).status_code == 409
    w.board.post(f"/schools/{w.sid}/plan", {"predicted_students": 1})
    db(w.app, "UPDATE schools SET plan_max=1 WHERE id=?", w.sid)
    d = w.person("dir@x.test", "director")
    w.person("s1@x.test", "student", d)
    u = User(w.app, "s2@x.test", "Second")
    mid = u.post(f"/schools/{w.sid}/join", {"role": "student", "location_id": w.loc}).json["id"]
    r = d.post(f"/schools/{w.sid}/members/{mid}/decide", {"decision": "approve"})
    assert r.status_code == 402 and "covers up to 1" in r.json["error"]


def test_plan_expiry_blocks_changes_and_payment_renews(world):
    w = world
    w.board.post(f"/schools/{w.sid}/plan", {"predicted_students": 250})
    db(w.app, "UPDATE schools SET paid_until=? WHERE id=?", 1, w.sid)
    assert w.board.get(f"/schools/{w.sid}").json["plan"]["state"] == "expired"
    assert w.board.post(f"/schools/{w.sid}/subjects", {"name": "Maths"}).status_code == 402
    assert w.board.get(f"/schools/{w.sid}").status_code == 200                              # reading stays open
    r = w.board.post(f"/schools/{w.sid}/plan/pay", {"months": 2})
    assert r.status_code == 201 and r.json["mzn_cents"] == 2 * 350000                       # Medium, two months
    p = w.board.get(f"/schools/{w.sid}").json["plan"]
    assert p["state"] == "active" and p["tier"] == "medium" and p["cap"] == 300
    assert w.board.post(f"/schools/{w.sid}/subjects", {"name": "Maths"}).status_code == 201
    with w.app.app_context():
        assert ledger.balance(ledger.REVENUE_SUBS, "MZN") == 700000


def test_management_can_extend_plan_with_reason(world, staff):
    w = world
    m = staff("management", "mg2@x.test")
    db(w.app, "UPDATE schools SET paid_until=1 WHERE id=?", w.sid)
    assert m.post(f"/staff/schools/{w.sid}/plan", {"days": 30}).status_code == 400
    assert m.post(f"/staff/schools/{w.sid}/plan", {"days": 30, "note": "Ministry pilot"}).status_code == 200
    assert w.board.get(f"/schools/{w.sid}").json["plan"]["state"] == "active"
    assert w.staff.post(f"/staff/schools/{w.sid}/plan", {"days": 30, "note": "Not allowed"}).status_code == 403
