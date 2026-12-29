import sqlite3
import time
from datetime import datetime, timedelta


def sql(app, query, *args):
    conn = sqlite3.connect(app.config["DATA_DIR"] + "/education.db")
    out = conn.execute(query, args).fetchall()
    conn.commit()
    conn.close()
    return out


def setup(make):
    t, s = make("t@x.test", "Teacher"), make("s@x.test", "Student")
    t.subscribe()
    s.buy("100")
    return t, s, t.course()


def test_teaching_needs_subscription(make):
    t = make("t@x.test")
    r = t.post("/courses", {})
    assert r.status_code == 402


def test_attended_lesson_splits_90_10(app, make):
    t, s, c = setup(make)
    lid = t.lesson(c).json["id"]
    assert s.post(f"/lessons/{lid}/book").status_code == 201
    assert (s.me()["wallet"], s.me()["held"]) == (9000, 1000)
    assert t.post(f"/lessons/{lid}/start").status_code == 200
    sql(app, "UPDATE bookings SET seconds=1800")
    assert t.post(f"/lessons/{lid}/end").status_code == 200
    assert (s.me()["wallet"], s.me()["held"], t.me()["earnings"]) == (9000, 0, 900)
    assert sql(app, "SELECT SUM(amount) FROM ledger_entries WHERE account='revenue:lesson_fees'")[0][0] == 100
    assert sql(app, "SELECT SUM(amount) FROM ledger_entries WHERE account='revenue:subscriptions'")[0][0] == 50000
    assert sql(app, "SELECT unit, SUM(amount) FROM ledger_entries GROUP BY unit") == [("CR", 0), ("MZN", 0)]
    assert t.post(f"/lessons/{lid}/end").status_code == 409
    assert t.me()["earnings"] == 900


def test_absent_or_brief_student_pays_nothing(app, make):
    t, s, c = setup(make)
    lid = t.lesson(c).json["id"]
    s.post(f"/lessons/{lid}/book")
    t.post(f"/lessons/{lid}/start")
    sql(app, "UPDATE bookings SET seconds=1799")
    t.post(f"/lessons/{lid}/attendance", {"user_id": s.id, "attendance": "present"})
    t.post(f"/lessons/{lid}/end")
    assert (s.me()["wallet"], t.me()["earnings"]) == (10000, 0)


def test_cancel_and_rebook(make):
    t, s, c = setup(make)
    lid = t.lesson(c).json["id"]
    for _ in range(2):
        assert s.post(f"/lessons/{lid}/book").status_code == 201
        assert s.post(f"/lessons/{lid}/unbook").status_code == 200
    s.post(f"/lessons/{lid}/book")
    assert t.post(f"/lessons/{lid}/cancel").status_code == 200
    assert (s.me()["wallet"], s.me()["held"]) == (10000, 0)


def test_no_credit_no_seat(make):
    t, s, c = setup(make)
    poor = make("p@x.test")
    lid = t.lesson(c).json["id"]
    assert poor.post(f"/lessons/{lid}/book").status_code == 402
    assert poor.me()["wallet"] == 0


def test_five_a_day_counts_teaching_and_learning(make):
    t, s, c = setup(make)
    s.subscribe()
    own = s.course()
    base = int((datetime.now() + timedelta(days=3)).replace(hour=6, minute=0).timestamp())
    at = lambda user, course, n: user.post(f"/courses/{course}/lessons",
                                           {"title": "Slot", "starts_at": base + n * 3600, "duration_min": 30})
    for n in range(3):
        assert at(s, own, n).status_code == 201
    others = [at(t, c, n).json["id"] for n in range(3, 5)]
    for lid in others:
        assert s.post(f"/lessons/{lid}/book").status_code == 201
    sixth = at(s, own, 8)
    assert sixth.status_code == 409 and "daily limit" in sixth.json["error"]
    assert at(t, c, 3).status_code == 409  # teacher clash


def test_manual_payments_wait_for_staff_and_reference_is_single_use(app, make, staff):
    app.config["PAYMENTS_MODE"] = "manual"
    admin, s = staff("management"), make("s@x.test")
    data = {"purpose": "credits", "credits": "20", "reference": "abc12345"}
    pid = s.post("/payments", data).json["id"]
    assert s.me()["wallet"] == 0
    assert s.post("/payments", data).status_code == 409
    assert s.post(f"/staff/finance/payments/{pid}", {"decision": "approve"}).status_code == 401
    assert staff("support").post(f"/staff/finance/payments/{pid}", {"decision": "approve"}).status_code == 403
    assert staff("board").post(f"/staff/finance/payments/{pid}", {"decision": "approve"}).status_code == 403
    assert admin.post(f"/staff/finance/payments/{pid}", {"decision": "approve"}).status_code == 200
    assert admin.post(f"/staff/finance/payments/{pid}", {"decision": "approve"}).status_code == 409
    assert s.me()["wallet"] == 2000


def test_payout_and_overdraw(app, make):
    t, s, c = setup(make)
    lid = t.lesson(c).json["id"]
    s.post(f"/lessons/{lid}/book")
    t.post(f"/lessons/{lid}/start")
    sql(app, "UPDATE bookings SET seconds=3600")
    t.post(f"/lessons/{lid}/end")
    assert t.post("/payouts", {"credits": "10", "destination": "840000000"}).status_code == 402
    assert t.post("/payouts", {"credits": "20", "destination": "840000000"}).status_code == 402
    assert t.post("/earnings/to-wallet", {"credits": "9"}).status_code == 200
    assert (t.me()["earnings"], t.me()["wallet"]) == (0, 900)


def test_csrf_header_required(app):
    assert app.test_client().post("/api/register", json={}).status_code == 403
