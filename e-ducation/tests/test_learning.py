import time

from test_money_and_limits import setup, sql

PDF = b"%PDF-1.4\n% student essay\n"


def make_assignment(t, c):
    now = int(time.time())
    r = t.post(f"/courses/{c}/assessments", {
        "kind": "exam", "title": "Final", "instructions": "", "opens_at": now - 10, "closes_at": now + 3600,
        "duration_min": 30, "weight": 10, "questions": [
            {"type": "choice", "prompt": "2+2?", "options": ["3", "4"], "answer": "4", "points": 5},
            {"type": "short", "prompt": "Capital?", "answer": "Maputo", "points": 5},
            {"type": "file", "prompt": "Upload your essay", "points": 10}]})
    assert r.status_code == 201, r.json
    return r.json["id"]


def test_exam_grading_and_library(app, make):
    t, s, c = setup(make)
    s.post(f"/courses/{c}/enroll")
    a = make_assignment(t, c)
    assert s.post(f"/assessments/{a}/begin").status_code == 201
    paper = s.get(f"/assessments/{a}").json["questions"]
    assert all("answer" not in q for q in paper)
    q1, q2, q3 = (q["id"] for q in paper)
    s.post(f"/assessments/{a}/answers/{q1}", {"value": "4"})
    s.post(f"/assessments/{a}/answers/{q2}", {"value": "  maputo "})
    path = f"/assessments/{a}/answers/{q3}"
    assert s.upload(path, {}, "essay.pdf", PDF).status_code == 400
    assert s.upload(path, {"consent": "yes"}, "essay.pdf", b"not a pdf").status_code == 400
    assert s.upload(path, {"consent": "yes"}, "essay.pdf", PDF).status_code == 200
    assert s.post(f"/assessments/{a}/submit").status_code == 200
    assert "score" not in s.get(f"/assessments/{a}").json
    assert s.get("/library").json["items"] == []
    attempt = t.get(f"/assessments/{a}/attempts").json["attempts"][0]
    assert attempt["status"] == "submitted"
    assert s.get(f"/assessments/{a}/attempts").status_code == 403
    assert t.post(f"/attempts/{attempt['id']}/grade", {"question_id": q3, "points": 8, "feedback": "Good"}).status_code == 200
    assert t.post(f"/assessments/{a}/release").status_code == 409  # still open
    sql(app, "UPDATE assessments SET closes_at=?", int(time.time()) - 1)
    assert t.post(f"/assessments/{a}/release").status_code == 200
    assert s.get(f"/assessments/{a}").json["score"] == {"got": 18, "total": 20}
    assert s.get(f"/courses/{c}").json["gradebook"]["final"] == 90.0
    [item] = s.get("/library").json["items"]
    assert (item["collection"], item["author"], item["subject"]) == ("original", "Student", "Algebra")


def add(user, title, author, year, subject, content):
    return user.upload("/library", {"collection": "publication", "title": title, "author": author, "year": year,
                                    "category": "Sciences", "subject": subject, "rights": "public_domain",
                                    "declare": "yes"}, title + ".pdf", b"%PDF-1.4 " + content)


def test_library_order_relevance_and_duplicates(app, make):
    a, b = make("a@x.test"), make("b@x.test")
    add(a, "Old", "Zed", 2001, "Physics", b"1")
    add(a, "Quiet", "Ana", 2020, "Physics", b"2")
    popular = add(a, "Popular", "Ana", 2020, "Physics", b"3").json["id"]
    add(a, "Bio", "Bea", 2020, "Biology", b"4")
    assert add(b, "Copy", "Me", 2022, "Physics", b"3").status_code == 409
    for user in (a, b):
        for _ in range(3):
            assert user.get(f"/library/{popular}/download").status_code == 200
    items = a.get("/library").json["items"]
    assert [i["title"] for i in items] == ["Bio", "Popular", "Quiet", "Old"]
    assert items[1]["relevance"] == 2  # one per person per day per action
    import os
    assert len(os.listdir(app.config["DATA_DIR"] + "/files")) == 4


def test_classroom_access_signals_and_recording(app, make):
    t, s, c = setup(make)
    stranger = make("z@x.test")
    lid = t.lesson(c).json["id"]
    s.post(f"/lessons/{lid}/book")
    assert s.post(f"/lessons/{lid}/join").status_code == 409
    t.post(f"/lessons/{lid}/start")
    assert stranger.post(f"/lessons/{lid}/join").status_code == 403
    tp, sp = t.post(f"/lessons/{lid}/join").json["peer"], s.post(f"/lessons/{lid}/join").json["peer"]
    assert t.post(f"/lessons/{lid}/signal", {"to": s.id, "data": {"x": 1}}).json["sent"]
    assert s.post(f"/lessons/{lid}/poll", {"peer": sp}).json["signals"][0]["data"] == {"x": 1}
    time.sleep(2.2)
    t.post(f"/lessons/{lid}/poll", {"peer": tp})
    s.post(f"/lessons/{lid}/poll", {"peer": sp})
    assert sql(app, "SELECT seconds FROM bookings")[0][0] == 2
    rid = t.post(f"/lessons/{lid}/recordings").json["id"]
    chunk = lambda n, d: t.c.post(f"/api/recordings/{rid}/chunk?seq={n}", data=d, headers={"X-EDU": "1"})
    assert chunk(0, b"\x1a\x45\xdf\xa3abc").status_code == 200
    assert chunk(0, b"\x1a\x45\xdf\xa3abc").json["next"] == 1
    assert chunk(5, b"zz").status_code == 409
    assert chunk(1, b"def").status_code == 200
    t.post(f"/recordings/{rid}/finish")
    sql(app, "UPDATE bookings SET seconds=10")
    t.post(f"/lessons/{lid}/end")
    assert s.get(f"/recordings/{rid}/video").status_code == 403
    assert s.post(f"/recordings/{rid}/unlock").status_code == 200
    assert s.get(f"/recordings/{rid}/video").data == b"\x1a\x45\xdf\xa3abcdef"
    assert t.me()["earnings"] == 900


def test_housekeeping_closes_forgotten_lessons(app, make):
    from app import jobs
    t, s, c = setup(make)
    lid = t.lesson(c).json["id"]
    s.post(f"/lessons/{lid}/book")
    sql(app, "UPDATE lessons SET starts_at=?", int(time.time()) - 86400)
    with app.app_context():
        jobs.tick()
    assert sql(app, "SELECT status FROM lessons")[0][0] == "cancelled"
    assert (s.me()["wallet"], s.me()["held"]) == (10000, 0)
