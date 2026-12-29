"""The Board: one view of every department, directives down, status reports up."""
from datetime import datetime

from ..core.compat import Blueprint, current_app, g, jsonify

from ..db import many, one, run, tx
from ..errors import require
from ..services import kpi
from ..staffsec import DEPARTMENTS, audit, staff_required
from ..validate import body, integer, now, text, when

bp = Blueprint("staff_board", __name__)
OWNER = {"Money": "management", "Growth": "management", "Marketplace": "management", "Learning": "management",
         "Class quality": "tech", "Customer service": "support"}
HEADLINES = ("revenue", "coverage", "active_students", "renewal", "refund_rate", "avg_tier", "backlog", "first_resp")
RANK = {"red": 0, "amber": 1, "green": 2, "none": 3}


def week_key(timestamp=None):
    d = datetime.fromtimestamp(timestamp or now(), current_app.config["TIMEZONE"]).isocalendar()
    return f"{d[0]}-W{d[1]:02d}"


@bp.get("/staff/board")
@staff_required("management", "tech", "support", write=False)
def overview():
    card = kpi.scorecard(30)
    groups = card["groups"]
    headline = [i for g_ in groups.values() for i in g_ if i["key"] in HEADLINES]
    headline.sort(key=lambda i: HEADLINES.index(i["key"]))
    dept = {}
    for d in ("management", "tech", "support"):
        inds = [i for name, items in groups.items() if OWNER[name] == d for i in items]
        dept[d] = {"red": sum(i["status"] == "red" for i in inds), "amber": sum(i["status"] == "amber" for i in inds),
                   "green": sum(i["status"] == "green" for i in inds)}
        last = one("SELECT * FROM dept_reports WHERE department=? ORDER BY week DESC LIMIT 1", d)
        dept[d]["report"] = last
        dept[d]["reported_this_week"] = bool(last and last["week"] == week_key())
        dept[d]["directives_open"] = one("SELECT COUNT(*) AS n FROM directives WHERE department=? AND status='open'", d)["n"]
        dept[d]["directives_overdue"] = one("SELECT COUNT(*) AS n FROM directives WHERE department=? AND status='open' AND due_at<?", d, now())["n"]
    worst = [{**i, "group": name, "owner": OWNER[name]} for name, items in groups.items() for i in items if i["status"] == "red"]
    return jsonify(
        headline=headline, departments=dept, red_flags=worst, week=week_key(),
        small_sample=next(i["value"] for i in groups["Marketplace"] if i["key"] == "lessons") < 30,
        incidents=many("SELECT id, title, severity, status, created_at FROM incidents WHERE status!='resolved' ORDER BY created_at DESC"),
        pending={"payments": one("SELECT COUNT(*) AS n FROM payments WHERE status='pending'")["n"],
                 "payouts": one("SELECT COUNT(*) AS n FROM payouts WHERE status='pending'")["n"],
                 "refunds": one("SELECT COUNT(*) AS n FROM refunds WHERE status='pending'")["n"]},
        series=kpi.series(30))


@bp.get("/staff/reports")
@staff_required("management", "tech", "support", write=False)
def reports():
    return jsonify(
        reports=many("""SELECT r.*, s.name AS author FROM dept_reports r JOIN staff s ON s.id=r.staff_id ORDER BY r.week DESC, r.department LIMIT 60"""),
        week=week_key())


@bp.post("/staff/reports")
@staff_required("management", "tech", "support")
def submit_report():
    data = body()
    require(data.get("status") in ("green", "amber", "red"), "Choose how the department is doing.")
    week = week_key()
    fields = (text(data, "summary", lo=20, hi=3000), text(data, "risks", "Risks", lo=0, hi=2000), text(data, "next_steps", "Next steps", lo=0, hi=2000))
    require(data["status"] == "green" or fields[1], "Say what the risk is when the status is not green.")
    run("""INSERT INTO dept_reports(department,week,status,summary,risks,next_steps,staff_id,created_at) VALUES (?,?,?,?,?,?,?,?)
        ON CONFLICT(department,week) DO UPDATE SET status=excluded.status, summary=excluded.summary, risks=excluded.risks,
        next_steps=excluded.next_steps, staff_id=excluded.staff_id, created_at=excluded.created_at""",
        g.staff["department"], week, data["status"], *fields, g.staff["id"], now())
    audit("report_submitted", week, data["status"])
    return jsonify(ok=True), 201


@bp.get("/staff/directives")
@staff_required("management", "tech", "support", write=False)
def directives():
    rows = many("""SELECT d.*, s.name AS issued_by_name FROM directives d JOIN staff s ON s.id=d.issued_by
                   ORDER BY (d.status='closed'), d.due_at LIMIT 100""")
    for r in rows:
        r["overdue"] = r["status"] == "open" and r["due_at"] < now()
        r["replies"] = many("SELECT y.body, y.created_at, s.name FROM directive_replies y JOIN staff s ON s.id=y.staff_id WHERE directive_id=? ORDER BY y.id", r["id"])
    return jsonify(rows)


@bp.post("/staff/directives")
@staff_required("board")
def issue_directive():
    data = body()
    require(data.get("department") in ("management", "tech", "support"), "Choose the department that must respond.")
    due = when(data, "due_at", "Due date")
    require(due > now(), "The due date must be in the future.")
    did = run("INSERT INTO directives(department,title,body,priority,due_at,issued_by,created_at) VALUES (?,?,?,?,?,?,?)",
              data["department"], text(data, "title", lo=5, hi=150), text(data, "body", "Details", lo=10, hi=3000),
              data.get("priority") if data.get("priority") in ("normal", "high") else "normal", due, g.staff["id"], now()).lastrowid
    audit("directive_issued", f"directive {did}", data["department"])
    return jsonify(id=did), 201


@bp.post("/staff/directives/<int:directive_id>/reply")
@staff_required("management", "tech", "support", "board")
def reply_directive(directive_id):
    d = one("SELECT * FROM directives WHERE id=?", directive_id)
    require(d, "Directive not found.", 404)
    require(g.staff["department"] in ("board", d["department"]), "Only the department concerned or the Board can reply.", 403)
    run("INSERT INTO directive_replies(directive_id,staff_id,body,created_at) VALUES (?,?,?,?)", directive_id, g.staff["id"], text(body(), "body", "Reply", hi=3000), now())
    audit("directive_reply", f"directive {directive_id}")
    return jsonify(ok=True), 201


@bp.post("/staff/directives/<int:directive_id>/close")
@staff_required("board")
def close_directive(directive_id):
    require(run("UPDATE directives SET status='closed', closed_at=? WHERE id=? AND status='open'", now(), directive_id).rowcount, "Already closed.", 409)
    audit("directive_closed", f"directive {directive_id}")
    return jsonify(ok=True)
