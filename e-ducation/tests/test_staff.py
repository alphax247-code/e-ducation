import os
import sqlite3
import time

from app import staffsec
from test_money_and_limits import setup, sql

H = {"X-EDU": "1"}


def taught_lesson(app, make):
    """A teacher with one finished, charged 10-credit lesson. Returns (teacher, student, lesson_id)."""
    t, s, c = setup(make)
    lid = t.lesson(c).json["id"]
    s.post(f"/lessons/{lid}/book")
    t.post(f"/lessons/{lid}/start")
    sql(app, "UPDATE bookings SET seconds=3600")
    t.post(f"/lessons/{lid}/end")
    return t, s, lid


def test_two_step_login(app, make):
    app.config["STAFF_2FA"] = True
    from werkzeug.security import generate_password_hash
    sql(app, "INSERT INTO staff(email,name,department,password_hash,created_at) VALUES ('b@x.test','Bea','board',?,1)", generate_password_hash("staffpassword1"))
    c = app.test_client()
    login = lambda **extra: c.post("/api/staff/login", json={"email": "b@x.test", "password": "staffpassword1", **extra}, headers=H)
    assert login().json["verified"] is False
    assert c.get("/api/staff/board").status_code == 401           # not usable before enrolment
    secret = c.post("/api/staff/2fa/start", json={}, headers=H).json["secret"]
    assert c.post("/api/staff/2fa/confirm", json={"code": "000000"}, headers=H).status_code == 400
    assert c.post("/api/staff/2fa/confirm", json={"code": staffsec.hotp(secret, int(time.time()) // 30)}, headers=H).json["verified"]
    assert c.get("/api/staff/board").status_code == 200
    c2 = app.test_client()
    r = c2.post("/api/staff/login", json={"email": "b@x.test", "password": "staffpassword1"}, headers=H)
    assert r.status_code == 401 and r.json["need_code"]
    r = c2.post("/api/staff/login", json={"email": "b@x.test", "password": "staffpassword1", "code": staffsec.hotp(secret, int(time.time()) // 30)}, headers=H)
    assert r.status_code == 200 and r.json["verified"]
    assert c2.post("/api/staff/login", json={"email": "b@x.test", "password": "wrong"}, headers=H).status_code == 401


def test_staff_session_is_separate_from_user_session(app, make, staff):
    u = make("u@x.test")
    assert u.get("/staff/kpi").status_code == 401
    assert staff("support").get("/me").json is None  # staff cookie is not a user session


def test_department_permissions(app, make, staff):
    mg, tech, sup, board = staff("management"), staff("tech"), staff("support"), staff("board")
    assert mg.get("/staff/kpi").status_code == 200 and board.get("/staff/kpi").status_code == 200
    assert tech.get("/staff/kpi").status_code == 403 and sup.get("/staff/kpi").status_code == 403
    assert sup.get("/staff/tickets").status_code == 200 and tech.get("/staff/tech/health").status_code == 200
    assert sup.get("/staff/tech/health").status_code == 403
    assert board.post("/staff/tech/backup").status_code == 403           # Board watches, does not operate
    assert board.post("/staff/people", {"email": "n@x.test", "name": "New", "department": "board", "password": "longpassword1"}).status_code == 403
    assert mg.post("/staff/people", {"email": "n@x.test", "name": "New", "department": "board", "password": "longpassword1"}).status_code == 403
    assert mg.post("/staff/people", {"email": "n@x.test", "name": "New", "department": "tech", "password": "longpassword1"}).status_code == 201
    assert staff("support", "other@x.test").get("/staff/people").status_code == 403


def test_ticket_flow_and_sla_numbers(app, make, staff):
    u, sup = make("u@x.test"), staff("support")
    tid = u.post("/help", {"category": "Payments and credits", "subject": "Credits missing", "body": "I paid but nothing arrived."}).json["id"]
    assert u.post("/help", {"category": "Nope", "subject": "Credits missing", "body": "x" * 12}).status_code == 400
    sql(app, "UPDATE tickets SET created_at=created_at-7200")
    queue = sup.get("/staff/tickets").json
    assert [t["subject"] for t in queue] == ["Credits missing"] and not queue[0]["overdue"]
    sql(app, "UPDATE tickets SET created_at=created_at-20000")
    assert sup.get("/staff/tickets").json[0]["overdue"]
    assert sup.post(f"/staff/tickets/{tid}/reply", {"body": "Customer paid twice?", "internal": True}).status_code == 201
    assert sup.post(f"/staff/tickets/{tid}/reply", {"body": "We found your payment and added the credits."}).status_code == 201
    mine = u.get(f"/help/{tid}").json
    assert [m["body"] for m in mine["messages"]][-1].startswith("We found") and len(mine["messages"]) == 2   # note hidden
    assert mine["ticket"]["status"] == "waiting_user"
    assert u.post(f"/help/{tid}/rate", {"rating": 5}).status_code == 409
    sup.post(f"/staff/tickets/{tid}/update", {"status": "resolved"})
    assert u.post(f"/help/{tid}/rate", {"rating": 5}).status_code == 200
    groups = staff("management", "m2@x.test").get("/staff/kpi").json["scorecard"]["groups"]["Customer service"]
    by = {i["key"]: i for i in groups}
    assert by["tickets"]["value"] == 1 and by["csat"]["value"] == 5 and by["sla"]["value"] == 100.0
    assert by["first_resp"]["value"] == 7.6 and by["first_resp"]["status"] == "amber"
    other = make("o@x.test")
    assert other.get(f"/help/{tid}").status_code == 404
    u.post(f"/help/{tid}/reply", {"body": "Thanks, but one more thing."})
    assert u.get(f"/help/{tid}").json["ticket"]["status"] == "open"


def test_refund_moves_money_back_with_the_same_split(app, make, staff):
    t, s, lid = taught_lesson(app, make)
    sup, mg = staff("support"), staff("management")
    assert (s.me()["wallet"], t.me()["earnings"]) == (9000, 900)
    r = sup.post("/staff/refunds", {"lesson_id": lid, "user_id": s.id, "reason": "Teacher left after 10 minutes"})
    assert r.status_code == 201
    assert sup.post("/staff/refunds", {"lesson_id": lid, "user_id": s.id, "reason": "again again"}).status_code == 409
    assert sup.post(f"/staff/finance/refunds/{r.json['id']}", {"decision": "approve"}).status_code == 403   # approval is management's
    assert mg.post(f"/staff/finance/refunds/{r.json['id']}", {"decision": "approve"}).status_code == 200
    assert (s.me()["wallet"], t.me()["earnings"]) == (10000, 0)
    assert sql(app, "SELECT COALESCE(SUM(amount),0) FROM ledger_entries WHERE account='revenue:lesson_fees'")[0][0] == 0
    assert sql(app, "SELECT unit, SUM(amount) FROM ledger_entries GROUP BY unit") == [("CR", 0), ("MZN", 0)]
    assert mg.post(f"/staff/finance/refunds/{r.json['id']}", {"decision": "approve"}).status_code == 409
    assert all(c["ok"] for c in staff("tech").get("/staff/tech/reconcile").json["checks"])


def test_refund_rules(app, make, staff):
    t, s, lid = taught_lesson(app, make)
    sup, mg = staff("support"), staff("management")
    assert t.post("/earnings/to-wallet", {"credits": "9"}).status_code == 200   # teacher already spent the earnings
    rid = sup.post("/staff/refunds", {"lesson_id": lid, "user_id": s.id, "reason": "Class never worked"}).json["id"]
    assert mg.post(f"/staff/finance/refunds/{rid}", {"decision": "approve"}).status_code == 402
    assert s.me()["wallet"] == 9000                                      # nothing half-done
    assert sql(app, "SELECT COUNT(*) FROM ledger_tx WHERE kind='refund'")[0][0] == 0
    mg.post(f"/staff/finance/refunds/{rid}", {"decision": "reject", "note": "Withdrawn"})
    sql(app, "UPDATE lessons SET ended_at=ended_at-?", 20 * 86400)
    assert sup.post("/staff/refunds", {"lesson_id": lid, "user_id": s.id, "reason": "too late now"}).status_code == 409


def test_indicators_match_the_ledger(app, make, staff):
    taught_lesson(app, make)
    mg = staff("management")
    card = mg.get("/staff/kpi?days=30").json["scorecard"]["groups"]
    val = {i["key"]: i["value"] for g in card.values() for i in g}
    assert val["gmv"] == 1000 and val["take"] == 10.0
    assert val["revenue"] == 50000 + 1000        # 500 MZN subscription + 1 credit fee (10 MZN)
    assert val["subscribers"] == 1 and val["lessons"] == 1 and val["active_students"] == 1 and val["active_teachers"] == 1
    assert val["coverage"] >= 100 and val["cash_in"] == 50000 + 10000 * 10
    assert val["refund_rate"] == 0.0 and val["new_users"] == 2
    assert mg.get("/staff/kpi?days=45").status_code == 400
    s = mg.get("/staff/kpi").json["series"]
    assert len(s["labels"]) == 30 and sum(s["signups"]) == 2 and sum(s["lessons"]) == 1 and sum(s["revenue"]) == 51000


def test_reconciliation_catches_tampering(app, make, staff):
    taught_lesson(app, make)
    tech = staff("tech")
    assert all(c["ok"] for c in tech.get("/staff/tech/reconcile").json["checks"])
    sql(app, "INSERT INTO ledger_entries(tx_id,account,unit,amount) VALUES (1,'wallet:1','CR',500)")
    failed = [c["name"] for c in tech.get("/staff/tech/reconcile").json["checks"] if not c["ok"]]
    assert any("balances" in n for n in failed)


def test_board_directives_and_reports(app, make, staff):
    board, mg, sup = staff("board"), staff("management"), staff("support")
    due = int(time.time()) + 86400
    d = board.post("/staff/directives", {"department": "support", "title": "Cut first reply time", "body": "Get under 4 hours.", "due_at": due})
    assert d.status_code == 201
    assert sup.post("/staff/directives", {"department": "tech", "title": "Not allowed", "body": "x" * 12, "due_at": due}).status_code == 403
    assert mg.post(f"/staff/directives/{d.json['id']}/reply", {"body": "Not ours"}).status_code == 403
    assert sup.post(f"/staff/directives/{d.json['id']}/reply", {"body": "Hired a second agent."}).status_code == 201
    sql(app, "UPDATE directives SET due_at=?", int(time.time()) - 60)
    assert sup.get("/staff/directives").json[0]["overdue"]
    assert board.get("/staff/board").json["departments"]["support"]["directives_overdue"] == 1
    assert sup.post("/staff/reports", {"status": "red", "summary": "Backlog is growing every day.", "risks": ""}).status_code == 400
    assert sup.post("/staff/reports", {"status": "red", "summary": "Backlog is growing every day.", "risks": "One agent on leave"}).status_code == 201
    assert sup.post("/staff/reports", {"status": "amber", "summary": "Improving after hiring help.", "risks": "Still thin"}).status_code == 201
    assert len(board.get("/staff/reports").json["reports"]) == 1                    # one per department per week, replaced
    overview = board.get("/staff/board").json
    assert overview["departments"]["support"]["report"]["status"] == "amber"
    assert overview["departments"]["tech"]["reported_this_week"] is False
    assert board.post("/staff/reports", {"status": "green", "summary": "x" * 25}).status_code == 403   # Board does not report to itself
    assert board.post(f"/staff/directives/{d.json['id']}/close").status_code == 200


def test_suspension_audit_incident_backup(app, make, staff):
    u, sup, tech = make("u@x.test"), staff("support"), staff("tech")
    assert sup.post(f"/staff/users/{u.id}/suspend", {"suspend": True, "reason": "Fraud chargeback"}).status_code == 200
    assert u.get("/me").json is None
    assert u.post("/login", {"email": "u@x.test", "phone": u.phone, "password": "password123"}).status_code == 403
    sup.post(f"/staff/users/{u.id}/suspend", {"suspend": False, "reason": "Cleared after review"})
    assert u.post("/login", {"email": "u@x.test", "phone": u.phone, "password": "password123"}).status_code == 200
    i = tech.post("/staff/incidents", {"title": "Video relay down", "severity": "major", "impact": "Mobile students cannot see video."}).json["id"]
    tech.post(f"/staff/incidents/{i}/update", {"body": "Restarted coturn.", "status": "resolved"})
    assert tech.get("/staff/incidents").json[0]["status"] == "resolved"
    name = tech.post("/staff/tech/backup").json["name"]
    assert os.path.getsize(f"{app.config['DATA_DIR']}/backups/{name}") > 0
    trail = [a["action"] for a in staff("management").get("/staff/audit").json]
    assert {"user_suspended", "user_restored", "incident_opened", "backup", "login"} <= set(trail)


def test_server_errors_are_logged_for_tech(app, make, staff):
    app.config["PROPAGATE_EXCEPTIONS"] = False
    app.testing = False
    app.add_url_rule("/api/boom", "boom", lambda: 1 / 0)
    assert app.test_client().get("/api/boom").status_code == 500
    health = staff("tech").get("/staff/tech/health").json
    assert health["errors_24h"] == 1 and "ZeroDivisionError" in health["errors"][0]["message"]
