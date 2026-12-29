"""Live support chat. Guests and members use a private token; staff work a queue. Everything is short-poll with dedupe."""
import secrets

from ..core.compat import Blueprint, current_app, g, jsonify, request

from ..db import many, one, run, tx
from ..errors import require
from ..security import record_failure, throttle
from ..staffsec import audit, staff_required
from ..validate import body, integer, now, text

bp = Blueprint("chat", __name__)
TOPICS = ("account", "payments", "lessons", "technical", "other")
TICKET_CATEGORY = {"account": "My account", "payments": "Payments and credits", "lessons": "Live class problem",
                   "technical": "Live class problem", "other": "Something else"}
IDLE_ACTIVE, IDLE_WAITING = 2 * 3600, 24 * 3600


def online_agents():
    return many("SELECT id FROM staff WHERE department='support' AND active=1 AND last_seen>?", now() - 90)


def _system(chat_id, code):
    run("INSERT INTO chat_messages(chat_id,sender,body,created_at) VALUES (?,'system',?,?)", chat_id, code, now())


def _by_token(token):
    c = one("SELECT * FROM chats WHERE token=?", token)
    require(c, "Chat not found.", 404)
    return c


def _view(c, after, staff_side=False):
    msgs = many("""SELECT m.id, m.sender, m.body, m.created_at, s.name AS staff_name FROM chat_messages m LEFT JOIN staff s ON s.id=m.staff_id
                   WHERE m.chat_id=? AND m.id>? ORDER BY m.id LIMIT 200""", c["id"], after)
    ahead = one("SELECT COUNT(*) n FROM chats WHERE status='waiting' AND id<?", c["id"])["n"] if c["status"] == "waiting" else 0
    out = {"id": c["id"], "status": c["status"], "topic": c["topic"], "messages": msgs, "queue_ahead": ahead, "rating": c["rating"],
           "agents_online": len(online_agents()), "agent": (one("SELECT name FROM staff WHERE id=?", c["assigned_to"]) or {}).get("name")}
    if staff_side:
        out.update(user_id=c["user_id"], guest_name=c["guest_name"], guest_contact=c["guest_contact"], ticket_id=c["ticket_id"], language=c["language"],
                   user=one("SELECT id, name, email, phone FROM users WHERE id=?", c["user_id"]) if c["user_id"] else None)
    return out


def _send(c, sender, data, staff_id=None):
    require(c["status"] != "closed", "This chat has ended. Start a new one if you still need help.", 409)
    content = text(data, "body", "Message", lo=1, hi=2000)
    nonce = str(data.get("nonce") or "")[:40] or None
    if nonce and one("SELECT 1 FROM chat_messages WHERE chat_id=? AND sender=? AND nonce=?", c["id"], sender, nonce):
        return
    run("INSERT INTO chat_messages(chat_id,sender,staff_id,body,nonce,created_at) VALUES (?,?,?,?,?,?)", c["id"], sender, staff_id, content, nonce, now())
    run("UPDATE chats SET last_message_at=? WHERE id=?", now(), c["id"])


@bp.post("/chat/start")
def start():
    data = body()
    topic = data.get("topic") if data.get("topic") in TOPICS else "other"
    ip = request.remote_addr or "?"
    if g.user:
        mine = one("SELECT token FROM chats WHERE user_id=? AND status!='closed'", g.user["id"])
        if mine:
            return jsonify(token=mine["token"], resumed=True)
        name, contact, uid = g.user["name"], g.user["email"], g.user["id"]
    else:
        name = text(data, "name", "Your name", lo=2, hi=80)
        contact = text(data, "contact", "Email or phone", lo=5, hi=120)
        uid = None
    throttle(f"chat:{ip}", limit=6, window=3600)
    record_failure(f"chat:{ip}")
    lang = data.get("language") if data.get("language") in current_app.config["LANGUAGES"] else "en"
    first = text(data, "message", "Your question", lo=3, hi=2000)
    token = secrets.token_urlsafe(24)
    with tx():
        cid = run("""INSERT INTO chats(user_id,guest_name,guest_contact,token,topic,language,created_at,last_message_at) VALUES (?,?,?,?,?,?,?,?)""",
                  uid, name, contact, token, topic, lang, now(), now()).lastrowid
        run("INSERT INTO chat_messages(chat_id,sender,body,created_at) VALUES (?,'user',?,?)", cid, first, now())
        _system(cid, "sys:queued" if online_agents() else "sys:offline")
    return jsonify(token=token), 201


@bp.get("/chat/<token>")
def poll(token):
    c = _by_token(token)
    return jsonify(_view(c, int(request.args.get("after", 0) or 0)))


@bp.post("/chat/<token>/send")
def send(token):
    c = _by_token(token)
    with tx():
        _send(c, "user", body())
    return jsonify(ok=True)


@bp.post("/chat/<token>/close")
def close(token):
    c = _by_token(token)
    if c["status"] != "closed":
        run("UPDATE chats SET status='closed', closed_at=? WHERE id=?", now(), c["id"])
        _system(c["id"], "sys:closed")
    return jsonify(ok=True)


@bp.post("/chat/<token>/rate")
def rate(token):
    c = _by_token(token)
    require(c["status"] == "closed", "You can rate a chat once it has ended.", 409)
    run("UPDATE chats SET rating=? WHERE id=?", integer(body(), "rating", "Rating", 1, 5), c["id"])
    return jsonify(ok=True)


# ---- staff side -------------------------------------------------------------------------------
def _chat(cid):
    c = one("SELECT * FROM chats WHERE id=?", cid)
    require(c, "Chat not found.", 404)
    return c


@bp.get("/staff/chats")
@staff_required("support", "management", "tech", write=False)
def queue():
    if g.staff["department"] == "support":
        run("UPDATE staff SET last_seen=? WHERE id=?", now(), g.staff["id"])   # polling this list is the presence heartbeat
    rows = many("""SELECT c.id, c.topic, c.status, c.created_at, c.last_message_at, c.language, COALESCE(u.name, c.guest_name) AS who,
                   c.user_id IS NOT NULL AS member, s.name AS agent, c.assigned_to,
                   (SELECT body FROM chat_messages WHERE chat_id=c.id AND sender='user' ORDER BY id DESC LIMIT 1) AS last_text
                   FROM chats c LEFT JOIN users u ON u.id=c.user_id LEFT JOIN staff s ON s.id=c.assigned_to
                   WHERE c.status!='closed' ORDER BY c.status='waiting' DESC, c.created_at LIMIT 100""")
    return jsonify(chats=rows, agents_online=len(online_agents()))


@bp.get("/staff/chats/<int:cid>")
@staff_required("support", "management", "tech", write=False)
def staff_view(cid):
    return jsonify(_view(_chat(cid), int(request.args.get("after", 0) or 0), staff_side=True))


@bp.post("/staff/chats/<int:cid>/claim")
@staff_required("support", "management")
def claim(cid):
    c = _chat(cid)
    require(c["status"] != "closed", "That chat has ended.", 409)
    require(c["assigned_to"] in (None, g.staff["id"]), "Another agent already has this chat.", 409)
    if c["assigned_to"] is None:
        run("UPDATE chats SET assigned_to=?, status='active' WHERE id=?", g.staff["id"], cid)
        _system(cid, "sys:joined")
        audit("chat.claim", cid)
    return jsonify(ok=True)


@bp.post("/staff/chats/<int:cid>/send")
@staff_required("support", "management")
def staff_send(cid):
    c = _chat(cid)
    require(c["assigned_to"] == g.staff["id"], "Take this chat first.", 409)
    with tx():
        _send(c, "staff", body(), g.staff["id"])
        run("UPDATE chats SET first_reply_at=COALESCE(first_reply_at, ?) WHERE id=?", now(), cid)
    return jsonify(ok=True)


@bp.post("/staff/chats/<int:cid>/close")
@staff_required("support", "management")
def staff_close(cid):
    c = _chat(cid)
    if c["status"] != "closed":
        run("UPDATE chats SET status='closed', closed_at=? WHERE id=?", now(), cid)
        _system(cid, "sys:closed")
        audit("chat.close", cid)
    return jsonify(ok=True)


@bp.post("/staff/chats/<int:cid>/ticket")
@staff_required("support", "management")
def to_ticket(cid):
    """Turn a chat that needs follow-up into a ticket carrying the transcript."""
    c = _chat(cid)
    require(c["user_id"], "Only signed-in members can have tickets. Ask the guest to sign up or reply by email.", 409)
    require(not c["ticket_id"], "This chat already has a ticket.", 409)
    lines = [f"{'Staff' if m['sender'] == 'staff' else 'User' if m['sender'] == 'user' else '--'}: {m['body']}"
             for m in many("SELECT sender, body FROM chat_messages WHERE chat_id=? ORDER BY id", cid) if not m["body"].startswith("sys:")]
    with tx():
        tid = run("INSERT INTO tickets(user_id,subject,category,created_at,updated_at,assigned_to) VALUES (?,?,?,?,?,?)",
                  c["user_id"], f"From live chat: {c['topic']}", TICKET_CATEGORY[c["topic"]], now(), now(), g.staff["id"]).lastrowid
        run("INSERT INTO ticket_messages(ticket_id,body,created_at) VALUES (?,?,?)", tid, "Chat transcript\n\n" + "\n".join(lines)[:3800], now())
        run("UPDATE chats SET ticket_id=?, status='closed', closed_at=? WHERE id=?", tid, now(), cid)
        _system(cid, "sys:ticket")
        audit("chat.ticket", cid, tid)
    return jsonify(ticket_id=tid)
