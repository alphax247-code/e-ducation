from test_schools import world  # noqa: F401


def setup_class_(w):
    d = w.person("dir@x.test", "director")
    c1 = d.post(f"/schools/{w.sid}/classes", {"name": "10A"}).json["id"]
    c2 = d.post(f"/schools/{w.sid}/classes", {"name": "11A"}).json["id"]
    cd = w.person("cd@x.test", "class_director", d)
    assert d.post(f"/schools/{w.sid}/classes/{c1}/directors", {"member_id": cd.mid}).status_code == 200
    s = w.person("stud@x.test", "student", d)
    assert d.post(f"/schools/{w.sid}/members/{s.mid}", {"class_id": c1}).status_code == 200
    clerk = w.person("clerk@x.test", "clerk", d)
    return d, cd, s, clerk, c1, c2


def test_term_report_access_and_rollover(world):
    w = world
    d, cd, s, clerk, c1, c2 = setup_class_(w)
    t = d.post(f"/schools/{w.sid}/terms", {"name": "Term 1", "starts_at": 1000, "ends_at": 2000})
    assert t.status_code == 201, t.json
    tid = t.json["id"]
    assert d.post(f"/schools/{w.sid}/terms", {"name": "Term 2", "starts_at": 2000, "ends_at": 3000}).status_code == 409   # one open term
    assert cd.post(f"/schools/{w.sid}/members/{s.mid}/remark", {"term_id": tid, "note": "Quiet but steady."}).status_code == 200
    assert clerk.post(f"/schools/{w.sid}/members/{s.mid}/remark", {"term_id": tid, "note": "Nope"}).status_code == 403
    # who may read the marks
    assert clerk.get(f"/schools/{w.sid}/students/{s.mid}/report").status_code == 403
    assert w.person("t1@x.test", "teacher", d).get(f"/schools/{w.sid}/students/{s.mid}/report").status_code == 403
    assert s.get(f"/schools/{w.sid}/students/{s.mid}/report?term={tid}").status_code == 200
    r = cd.get(f"/schools/{w.sid}/students/{s.mid}/report?term={tid}")
    assert r.status_code == 200 and r.json["remarks"][0]["note"] == "Quiet but steady."
    # the student's own look is not logged; the class director's is, and the student can read the log
    log = s.get(f"/schools/{w.sid}/students/{s.mid}/access-log").json
    assert [x["what"] for x in log] == ["report"] and log[0]["viewer"] == "Cd"
    assert clerk.get(f"/schools/{w.sid}/students/{s.mid}/access-log").status_code == 403
    # promotion needs a closed term; with no marks nobody passes unless everyone is asked
    body = {"from_class_id": c1, "to_class_id": c2, "term_id": tid}
    assert d.post(f"/schools/{w.sid}/rollover", body).status_code == 409
    assert d.post(f"/schools/{w.sid}/terms/{tid}/close", {}).status_code == 200
    assert d.post(f"/schools/{w.sid}/terms/{tid}/close", {}).status_code == 409
    assert cd.post(f"/schools/{w.sid}/members/{s.mid}/remark", {"term_id": tid, "note": "Late"}).status_code == 409
    assert d.post(f"/schools/{w.sid}/rollover", body).json == {"moved": [], "kept": ["Stud"]}
    assert d.post(f"/schools/{w.sid}/rollover", {**body, "everyone": True}).json["moved"] == ["Stud"]
    assert s.get(f"/schools/{w.sid}/students/{s.mid}/transcript").status_code == 200
