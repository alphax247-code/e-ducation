"""Help desk, user side."""
from ..core.compat import Blueprint, g, jsonify

from ..db import many, one, run, tx
from ..errors import require
from ..security import login_required
from ..validate import body, integer, now, text

bp = Blueprint("help", __name__)
CATEGORIES = ("Payments and credits", "Live class problem", "Teaching", "Library", "My account", "Something else")


def _mine(ticket_id):
    row = one("SELECT * FROM tickets WHERE id=? AND user_id=?", ticket_id, g.user["id"])
    require(row, "Ticket not found.", 404)
    return row


@bp.get("/help")
@login_required
def mine():
    return jsonify(categories=CATEGORIES, tickets=many(
        "SELECT id, subject, status, category, created_at, updated_at, rating FROM tickets WHERE user_id=? ORDER BY updated_at DESC", g.user["id"]),
        lessons=many("""SELECT l.id, l.title, l.starts_at FROM bookings b JOIN lessons l ON l.id=b.lesson_id
                        WHERE b.user_id=? ORDER BY l.starts_at DESC LIMIT 10""", g.user["id"]))


@bp.post("/help")
@login_required
def open_ticket():
    data = body()
    require(data.get("category") in CATEGORIES, "Choose what this is about.")
    require(len(many("SELECT id FROM tickets WHERE user_id=? AND status!='resolved'", g.user["id"])) < 10,
            "You have many open tickets. Please wait for replies or close some first.", 429)
    lesson = integer(data, "lesson_id") if data.get("lesson_id") else None
    with tx():
        tid = run("""INSERT INTO tickets(user_id,subject,category,lesson_id,created_at,updated_at) VALUES (?,?,?,?,?,?)""",
                  g.user["id"], text(data, "subject", lo=5, hi=150), data["category"], lesson, now(), now()).lastrowid
        run("INSERT INTO ticket_messages(ticket_id,body,created_at) VALUES (?,?,?)", tid, text(data, "body", "Message", lo=10, hi=4000), now())
    return jsonify(id=tid), 201


@bp.get("/help/<int:ticket_id>")
@login_required
def view(ticket_id):
    t = _mine(ticket_id)
    return jsonify(ticket=t, messages=many("""SELECT m.id, m.body, m.created_at, m.from_staff IS NOT NULL AS from_staff FROM ticket_messages m
        WHERE m.ticket_id=? AND m.internal=0 ORDER BY m.id""", ticket_id))


@bp.post("/help/<int:ticket_id>/reply")
@login_required
def reply(ticket_id):
    _mine(ticket_id)
    with tx():
        run("INSERT INTO ticket_messages(ticket_id,body,created_at) VALUES (?,?,?)", ticket_id, text(body(), "body", "Message", hi=4000), now())
        run("UPDATE tickets SET status='open', resolved_at=NULL, updated_at=? WHERE id=?", now(), ticket_id)
    return jsonify(ok=True), 201


@bp.post("/help/<int:ticket_id>/rate")
@login_required
def rate(ticket_id):
    t = _mine(ticket_id)
    require(t["status"] == "resolved", "You can rate a ticket once it is resolved.", 409)
    run("UPDATE tickets SET rating=? WHERE id=?", integer(body(), "rating", "Rating", 1, 5), ticket_id)
    return jsonify(ok=True)
