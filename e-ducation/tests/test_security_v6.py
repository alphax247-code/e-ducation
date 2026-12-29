from test_money_v4 import db
from test_records import setup_class_
from test_schools import world  # noqa: F401


def test_headers(app):
    r = app.test_client().get("/api/me")
    assert r.headers["X-Frame-Options"] == "DENY" and "frame-ancestors 'none'" in r.headers["Content-Security-Policy"]


def test_other_school_cannot_touch_this_one(world, make):
    w = world
    d, cd, s, clerk, c1, c2 = setup_class_(w)
    outsider = make("out@x.test", "Out Sider")
    sid2 = outsider.post("/schools", {"name": "Other School", "kind": "Primary", "country": "Mozambique", "registration_no": "REG-999",
                                      "authority": "Ministry", "contact_email": "o@o.test", "contact_phone": "+258841000009", "location": "Beira", "predicted_students": 40}).json["id"]
    w.staff.post(f"/staff/schools/{sid2}", {"decision": "certify"})
    for method, path, data in [("get", f"/schools/{w.sid}/students/{s.mid}/report", None), ("get", f"/schools/{w.sid}/students/{s.mid}/transcript", None),
                               ("get", f"/schools/{w.sid}/students/{s.mid}/access-log", None),
                               ("post", f"/schools/{w.sid}/terms", {"name": "T", "starts_at": 1, "ends_at": 2}),
                               ("post", f"/schools/{w.sid}/rollover", {"from_class_id": c1, "to_class_id": c2, "term_id": 1}),
                               ("post", f"/schools/{w.sid}/members/{s.mid}/guardians", {"email": "out@x.test"}),
                               ("get", f"/schools/{w.sid}/plan", None), ("post", f"/schools/{w.sid}/plan/pay", {"months": 1})]:
        r = getattr(outsider, method)(path, data) if data is not None else getattr(outsider, method)(path)
        assert r.status_code in (403, 404), (path, r.status_code)
    # ids from this school used inside the other school's routes find nothing
    assert outsider.get(f"/schools/{sid2}/students/{s.mid}/report").status_code in (403, 404)


def test_suspended_school_is_read_only(world):
    w = world
    d, cd, s, clerk, c1, c2 = setup_class_(w)
    assert w.staff.post(f"/staff/schools/{w.sid}", {"decision": "suspend", "note": "Under review"}).status_code == 200
    assert d.post(f"/schools/{w.sid}/members/{s.mid}", {"class_id": c2}).status_code in (402, 409)
    assert d.post(f"/schools/{w.sid}/terms", {"name": "T9", "starts_at": 1, "ends_at": 2}).status_code in (402, 409)


def test_expired_plan_blocks_writes(world):
    w = world
    d, cd, s, clerk, c1, c2 = setup_class_(w)
    db(w.app, "UPDATE schools SET paid_until=1 WHERE id=?", w.sid)
    assert d.post(f"/schools/{w.sid}/members/{s.mid}", {"class_id": c2}).status_code == 402
    assert d.get(f"/schools/{w.sid}/students/{s.mid}/report").status_code == 200      # reading stays possible
