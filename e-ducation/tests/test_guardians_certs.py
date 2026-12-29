from app.services import grading
from test_money_v4 import db, one_row
from test_records import setup_class_
from test_schools import world  # noqa: F401


def test_guardian_link_is_consented_and_read_only(world, make):
    w = world
    d, cd, s, clerk, c1, c2 = setup_class_(w)
    mum = make("mum@x.test", "Mum Parent")
    assert clerk.post(f"/schools/{w.sid}/members/{s.mid}/guardians", {"email": "nobody@x.test"}).status_code == 404
    assert cd.post(f"/schools/{w.sid}/members/{s.mid}/guardians", {"email": "mum@x.test"}).status_code == 403   # class directors do not link
    r = clerk.post(f"/schools/{w.sid}/members/{s.mid}/guardians", {"email": "mum@x.test", "relation": "Mother"})
    assert r.status_code == 201
    assert mum.get("/my/children").json == []                              # nothing before she accepts
    assert clerk.post(f"/schools/{w.sid}/members/{s.mid}/guardians", {"email": "mum@x.test"}).status_code == 409
    assert mum.post(f"/guardianships/{r.json['id']}/decide", {"decision": "accept"}).status_code == 200
    kids = mum.get("/my/children").json
    assert kids[0]["student"] == "Stud" and kids[0]["school"] == "Escola Nova"
    assert mum.get(f"/schools/{w.sid}/students/{s.mid}/report").status_code == 200
    # a stranger gets nothing, and the guardian's looks are logged for the student to see
    other = make("other@x.test", "Other Person")
    assert other.get(f"/schools/{w.sid}/students/{s.mid}/report").status_code == 403
    assert {x["viewer"] for x in s.get(f"/schools/{w.sid}/students/{s.mid}/access-log").json} == {"Mum Parent"}
    assert mum.post(f"/schools/{w.sid}/students/{s.mid}/report", {}).status_code == 405                      # no writes
    assert mum.post(f"/guardianships/{r.json['id']}/end").status_code == 200
    assert mum.get("/my/children").json == []


def test_certificate_issue_verify_revoke(app, make, staff, monkeypatch):
    t, st = make("teach@x.test", "Teacher One"), make("learn@x.test", "Learner One")
    db(app, "INSERT INTO courses(teacher_id,title,subject,category,level,language,description,experience,syllabus,price_cents,capacity,created_at) VALUES (?,?,?,?,?,?,?,?,?,0,5,1)",
       t.id, "Algebra basics", "Maths", "School", "Beginner", "en", "d" * 30, "e" * 30, "s" * 30)
    cid = one_row(app, "SELECT id FROM courses")["id"]
    assert st.post(f"/courses/{cid}/certificate").status_code == 403                       # not enrolled
    db(app, "INSERT INTO enrollments(course_id,user_id,created_at) VALUES (?,?,1)", cid, st.id)
    assert st.post(f"/courses/{cid}/certificate").status_code == 409                       # nothing finished yet
    db(app, "INSERT INTO lessons(course_id,teacher_id,title,starts_at,duration_min,price_cents,status) VALUES (?,?,?,1,30,0,'ended')", cid, t.id, "L1")
    real = grading.gradebook
    monkeypatch.setattr(grading, "gradebook", lambda c, u: {"results": [], "final": 30.0, "attendance": {"total": 1, "present": 1}})
    assert st.post(f"/courses/{cid}/certificate").status_code == 409                       # below the pass mark
    monkeypatch.setattr(grading, "gradebook", lambda c, u: {"results": [], "final": 81.5, "attendance": {"total": 1, "present": 1}})
    code = st.post(f"/courses/{cid}/certificate").json["code"]
    assert st.post(f"/courses/{cid}/certificate").json["code"] == code                    # idempotent
    pub = app.test_client().get(f"/api/verify/{code}")                                     # no login
    assert pub.status_code == 200 and pub.json["valid"] and pub.json["student"] == "Learner One" and pub.json["final"] == 81.5
    assert "email" not in pub.json
    assert app.test_client().get("/api/verify/nope").status_code == 404
    s = staff("support")
    assert s.post(f"/staff/certificates/{code}/revoke", {"note": "x"}).status_code == 400
    assert s.post(f"/staff/certificates/{code}/revoke", {"note": "Issued in error"}).status_code == 200
    assert app.test_client().get(f"/api/verify/{code}").json["valid"] is False
    monkeypatch.setattr(grading, "gradebook", real)
