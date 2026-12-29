"""Customer service: ticket queue, user lookup, refund requests, library reports, suspensions."""
from ..core.compat import Blueprint, current_app, g, jsonify, request

from ..db import many, one, run, tx
from ..errors import require
from ..services import ledger
from ..staffsec import audit, staff_required
from ..validate import body, integer, now, text

bp = Blueprint("staff_support", __name__)
SUPPORT = ("support", "management")
STATUSES = ("open", "waiting_user", "resolved")


def _ticket(ticket_id):
    row = one("""SELECT t.*, u.name AS user_name, u.email AS user_email, s.name AS assignee FROM tickets t
                 JOIN users u ON u.id=t.user_id LEFT JOIN staff s ON s.id=t.assigned_to WHERE t.id=?""", ticket_id)
    require(row, "Ticket not found.", 404)
    return row


@bp.get("/staff/tickets")
@staff_required("support", "management", "tech", write=False)
def queue():
    status, who = request.args.get("status", "active"), request.args.get("assigned", "")
    sql = """SELECT t.id, t.subject, t.category, t.priority, t.status, t.created_at, t.updated_at, t.first_response_at,
             u.name AS user_name, s.name AS assignee FROM tickets t JOIN users u ON u.id=t.user_id
             LEFT JOIN staff s ON s.id=t.assigned_to WHERE 1=1"""
    args = []
    if status == "active":
        sql += " AND t.status!='resolved'"
    elif status in STATUSES:
        sql += " AND t.status=?"
        args.append(status)
    if who == "me":
        sql += " AND t.assigned_to=?"
        args.append(g.staff["id"])
    elif who == "none":
        sql += " AND t.assigned_to IS NULL"
    rows = many(sql + " ORDER BY CASE t.priority WHEN 'urgent' THEN 0 WHEN 'high' THEN 1 ELSE 2 END, t.created_at LIMIT 200", *args)
    limit = current_app.config["SLA_FIRST_RESPONSE_HOURS"] * 3600
    for r in rows:
        r["overdue"] = r["first_response_at"] is None and now() - r["created_at"] > limit
    return jsonify(rows)


@bp.get("/staff/tickets/<int:ticket_id>")
@staff_required("support", "management", "tech", write=False)
def detail(ticket_id):
    t = _ticket(ticket_id)
    return jsonify(ticket=t, messages=many("""SELECT m.*, s.name AS staff_name FROM ticket_messages m
        LEFT JOIN staff s ON s.id=m.from_staff WHERE m.ticket_id=? ORDER BY m.id""", ticket_id),
        lessons=many("""SELECT l.id, l.title, l.starts_at, b.status, b.price_cents FROM bookings b JOIN lessons l ON l.id=b.lesson_id
                        WHERE b.user_id=? ORDER BY l.starts_at DESC LIMIT 15""", t["user_id"]))


@bp.post("/staff/tickets/<int:ticket_id>/reply")
@staff_required(*SUPPORT)
def reply(ticket_id):
    t = _ticket(ticket_id)
    data = body()
    internal = bool(data.get("internal"))
    with tx():
        run("INSERT INTO ticket_messages(ticket_id,from_staff,body,internal,created_at) VALUES (?,?,?,?,?)",
            ticket_id, g.staff["id"], text(data, "body", "Message", hi=4000), int(internal), now())
        if not internal:
            run("""UPDATE tickets SET status='waiting_user', updated_at=?, first_response_at=COALESCE(first_response_at,?),
                   assigned_to=COALESCE(assigned_to,?) WHERE id=?""", now(), now(), g.staff["id"], ticket_id)
    audit("ticket_note" if internal else "ticket_reply", f"ticket {ticket_id}")
    return jsonify(ok=True), 201


@bp.post("/staff/tickets/<int:ticket_id>/update")
@staff_required(*SUPPORT)
def update(ticket_id):
    _ticket(ticket_id)
    data = body()
    if "status" in data:
        require(data["status"] in STATUSES, "Choose a valid status.")
        run("UPDATE tickets SET status=?, resolved_at=?, updated_at=? WHERE id=?", data["status"],
            now() if data["status"] == "resolved" else None, now(), ticket_id)
    if "priority" in data:
        require(data["priority"] in ("normal", "high", "urgent"), "Choose a valid priority.")
        run("UPDATE tickets SET priority=? WHERE id=?", data["priority"], ticket_id)
    if "assign" in data:
        who = g.staff["id"] if data["assign"] == "me" else None
        run("UPDATE tickets SET assigned_to=? WHERE id=?", who, ticket_id)
    audit("ticket_updated", f"ticket {ticket_id}", {k: v for k, v in data.items()})
    return jsonify(ok=True)


@bp.get("/staff/users")
@staff_required("support", "management", "tech", write=False)
def find_users():
    q = f"%{request.args.get('q', '').strip()}%"
    require(len(q) > 3, "Type at least 2 characters.")
    return jsonify(many("SELECT id, name, email, suspended, teacher_until, created_at FROM users WHERE name LIKE ? OR email LIKE ? ORDER BY id DESC LIMIT 30", q, q))


@bp.get("/staff/users/<int:user_id>")
@staff_required("support", "management", "tech", write=False)
def user_360(user_id):
    u = one("SELECT id, name, email, suspended, teacher_until, created_at FROM users WHERE id=?", user_id)
    require(u, "User not found.", 404)
    audit("user_viewed", f"user {user_id}")
    return jsonify(
        user=u, wallet=ledger.balance(ledger.wallet(user_id)), held=ledger.balance(ledger.held(user_id)),
        earnings=ledger.balance(ledger.earnings(user_id)),
        bookings=many("""SELECT l.id AS lesson_id, l.title, l.starts_at, l.status AS lesson_status, b.status, b.seconds, b.attendance,
            b.price_cents FROM bookings b JOIN lessons l ON l.id=b.lesson_id WHERE b.user_id=? ORDER BY l.starts_at DESC LIMIT 20""", user_id),
        payments=many("SELECT id, purpose, mzn_cents, credits_cents, status, created_at, reference FROM payments WHERE user_id=? ORDER BY id DESC LIMIT 10", user_id),
        tickets=many("SELECT id, subject, status, created_at FROM tickets WHERE user_id=? ORDER BY id DESC LIMIT 10", user_id),
        connection=many("""SELECT q.lesson_id, ROUND(AVG(q.tier),1) AS tier, ROUND(100*AVG(q.loss),1) AS loss, MAX(q.created_at) AS at
            FROM quality_samples q WHERE q.user_id=? GROUP BY q.lesson_id ORDER BY at DESC LIMIT 5""", user_id))


@bp.post("/staff/users/<int:user_id>/suspend")
@staff_required(*SUPPORT)
def suspend(user_id):
    data = body()
    on = 1 if data.get("suspend") else 0
    reason = text(data, "reason", "Reason", lo=5, hi=300)
    require(one("SELECT 1 FROM users WHERE id=?", user_id), "User not found.", 404)
    run("UPDATE users SET suspended=? WHERE id=?", on, user_id)
    if on:
        run("DELETE FROM sessions WHERE user_id=?", user_id)
    audit("user_suspended" if on else "user_restored", f"user {user_id}", reason)
    return jsonify(ok=True)


@bp.post("/staff/refunds")
@staff_required(*SUPPORT)
def request_refund():
    data = body()
    lesson_id, user_id = integer(data, "lesson_id"), integer(data, "user_id")
    with tx():
        b = one("SELECT b.*, l.ended_at FROM bookings b JOIN lessons l ON l.id=b.lesson_id WHERE b.lesson_id=? AND b.user_id=?", lesson_id, user_id)
        require(b and b["status"] == "charged", "Only a lesson the student was charged for can be refunded.", 409)
        window = current_app.config["REFUND_WINDOW_DAYS"] * 86400
        require(now() - (b["ended_at"] or 0) <= window, f"Refunds are possible within {current_app.config['REFUND_WINDOW_DAYS']} days of the lesson.", 409)
        require(not one("SELECT 1 FROM refunds WHERE lesson_id=? AND user_id=? AND status IN ('pending','approved')", lesson_id, user_id),
                "A refund was already requested for this lesson.", 409)
        rid = run("""INSERT INTO refunds(lesson_id,user_id,ticket_id,amount_cents,reason,requested_by,created_at)
                     VALUES (?,?,?,?,?,?,?)""", lesson_id, user_id, data.get("ticket_id") or None, b["price_cents"],
                  text(data, "reason", "Reason", lo=5, hi=500), g.staff["id"], now()).lastrowid
    audit("refund_requested", f"refund {rid}", f"lesson {lesson_id}, user {user_id}")
    return jsonify(id=rid), 201


@bp.get("/staff/library-reports")
@staff_required("support", "management", write=False)
def library_reports():
    return jsonify(many("""SELECT r.*, i.title, i.author, i.collection, u.name AS reporter FROM reports r
        JOIN library_items i ON i.id=r.item_id JOIN users u ON u.id=r.user_id WHERE r.status='open' ORDER BY r.id"""))


@bp.post("/staff/library-reports/<int:report_id>")
@staff_required(*SUPPORT)
def decide_report(report_id):
    remove = body().get("decision") == "remove"
    with tx():
        r = one("SELECT * FROM reports WHERE id=? AND status='open'", report_id)
        require(r, "This report is already handled.", 409)
        if remove:
            run("UPDATE library_items SET removed=1 WHERE id=?", r["item_id"])
        run("UPDATE reports SET status=? WHERE id=?", "removed" if remove else "dismissed", report_id)
    audit("library_removed" if remove else "report_dismissed", f"report {report_id}", f"item {r['item_id']}")
    return jsonify(ok=True)
