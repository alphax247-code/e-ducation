import time

from app import jobs, notify
from test_money_and_limits import sql


def setup(make, app):
    t, s = make("t@x.com", "Teach"), make("s@x.com", "Stud")
    t.subscribe(); s.buy("50")
    return t, s, t.course()


def when(hours):
    return int(time.time()) + hours * 3600


def test_plan_hidden_until_published_then_students_told(make, app):
    t, s, c = setup(make, app)
    lid = t.lesson(c, offset=7200).json["id"]
    s.post(f"/lessons/{lid}/book")
    plan = {"objectives": "Solve linear equations in one variable.", "agenda": [{"topic": "Warm-up", "minutes": 10}, {"topic": "Practice", "minutes": 40}],
            "homework": "Exercises 1-5"}
    assert t.post(f"/lessons/{lid}/plan", plan).json["status"] == "draft"
    assert s.get(f"/lessons/{lid}/plan").status_code in (403, 404)
    assert t.post(f"/lessons/{lid}/plan", {**plan, "publish": True}).json["status"] == "published"
    got = s.get(f"/lessons/{lid}/plan").json
    assert got["plan"]["agenda"][1]["minutes"] == 40
    assert any(n["kind"] == "plan_published" for n in s.get("/notifications").json)
    assert any(m["to"] == "s@x.com" for m in notify.SENT[-3:])
    assert s.get("/me").json["unread"] >= 1


def test_plan_validation(make, app):
    t, s, c = setup(make, app)
    lid = t.lesson(c, offset=7200, minutes=30).json["id"]
    assert t.post(f"/lessons/{lid}/plan", {"agenda": [{"topic": "Too long", "minutes": 45}]}).status_code == 400
    assert t.post(f"/lessons/{lid}/plan", {"objectives": "short", "publish": True}).status_code == 400
    assert s.post(f"/lessons/{lid}/plan", {"objectives": "I am not the teacher at all"}).status_code in (403, 404)


def test_weekly_schedule_and_daily_limit_is_all_or_nothing(make, app):
    t, s, c = setup(make, app)
    noon = (when(48) // 86400) * 86400 + 8 * 3600   # mid-day locally, so a day never straddles midnight
    r = t.post(f"/courses/{c}/schedule", {"title": "Weekly", "starts_at": noon, "duration_min": 30, "repeat_weeks": 3,
                                          "objectives": "Practise graphs of lines.", "publish": True})
    assert r.status_code == 201 and len(r.json["ids"]) == 4
    # fill a day in week 2 so a new series would break the limit
    base = noon + 7 * 86400
    for i in range(1, 5):
        t.post(f"/courses/{c}/lessons", {"title": f"Filler {i}", "starts_at": base + i * 7200, "duration_min": 30})
    before = sql(app, "SELECT COUNT(*) FROM lessons")[0][0]
    bad = t.post(f"/courses/{c}/schedule", {"title": "Clash", "starts_at": noon + 3 * 3600, "duration_min": 30, "repeat_weeks": 2})
    assert bad.status_code == 409 and "Nothing was scheduled" in bad.json["error"]
    assert sql(app, "SELECT COUNT(*) FROM lessons")[0][0] == before


def test_reschedule_informs_students_and_checks_clashes(make, app):
    t, s, c = setup(make, app)
    a = t.lesson(c, offset=7200).json["id"]
    s.post(f"/lessons/{a}/book")
    new = when(30)
    assert t.post(f"/lessons/{a}/reschedule", {"starts_at": new}).status_code == 200
    assert sql(app, "SELECT starts_at FROM lessons WHERE id=?", a)[0][0] == new
    assert any(n["kind"] == "rescheduled" for n in s.get("/notifications").json)
    # a student with another class at the new time blocks the move
    other = make("o@x.com", "Other"); other.subscribe()
    c2 = other.course()
    b = other.lesson(c2, offset=3600 * 40).json["id"]
    s.post(f"/lessons/{b}/book")
    assert t.post(f"/lessons/{a}/reschedule", {"starts_at": when(40)}).status_code == 409
    assert t.post(f"/lessons/{a}/reschedule", {"starts_at": when(31)}).status_code == 200  # moving within its own day still allowed


def test_reminders_once_and_teacher_nudge(make, app):
    t, s, c = setup(make, app)
    lid = t.lesson(c, offset=1800).json["id"]
    s.post(f"/lessons/{lid}/book")
    with app.app_context():
        jobs.remind(int(time.time())); jobs.remind(int(time.time()))
    mine = [n for n in s.get("/notifications").json if n["kind"] == "reminder"]
    assert len(mine) == 1
    assert any(n["kind"] == "plan_missing" for n in t.get("/notifications").json)
    assert s.post("/notifications/read", {"ids": "all"}).status_code == 200
    assert s.me()["unread"] == 0


def test_whats_next_and_ics(make, app):
    t, s, c = setup(make, app)
    a = t.lesson(c, offset=7200).json["id"]
    s.post(f"/lessons/{a}/book")
    assert t.get("/next").json["teaching"][0]["id"] == a
    assert s.get("/next").json["learning"][0]["objectives"] is None
    ics = s.get(f"/lessons/{a}/calendar.ics")
    assert ics.status_code == 200 and b"BEGIN:VEVENT" in ics.data
    assert make("z@x.com").get(f"/lessons/{a}/calendar.ics").status_code == 403
