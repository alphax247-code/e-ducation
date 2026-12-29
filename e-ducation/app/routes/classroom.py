"""Live classroom: access control, WebRTC signalling by short polling, chat and attendance time."""
import base64
import hashlib
import hmac
import secrets

from ..core.compat import Blueprint, current_app, g, jsonify

from ..db import many, one, run
from ..errors import require
from ..security import login_required
from ..services import quality, room
from ..validate import body, integer, now, text
from .lessons import get_lesson

bp = Blueprint("classroom", __name__)


def access(lesson_id):
    lesson = get_lesson(lesson_id)
    require(lesson["status"] == "live",
            "The teacher has not started yet." if lesson["status"] == "scheduled" else "This lesson is closed.", 409)
    teacher = lesson["teacher_id"] == g.user["id"]
    if not teacher:
        require(one("SELECT 1 FROM bookings WHERE lesson_id=? AND user_id=? AND status='held'",
                    lesson_id, g.user["id"]), "Reserve a seat to enter this classroom.", 403)
    return lesson, teacher


def ice_servers():
    cfg = current_app.config
    servers = [{"urls": cfg["STUN_URL"]}] if cfg["STUN_URL"] else []
    if cfg["TURN_URL"] and cfg["TURN_SECRET"]:
        # Short-lived credentials (coturn "use-auth-secret").
        username = f"{now() + 6 * 3600}:{g.user['id']}"
        digest = hmac.new(cfg["TURN_SECRET"].encode(), username.encode(), hashlib.sha1).digest()
        servers.append({"urls": cfg["TURN_URL"].split(","), "username": username,
                        "credential": base64.b64encode(digest).decode()})
    return servers


@bp.post("/lessons/<int:lesson_id>/join")
@login_required
def join(lesson_id):
    lesson, teacher = access(lesson_id)
    peer = secrets.token_hex(8)
    room.join(lesson_id, g.user, peer, teacher)
    return jsonify(peer=peer, teacher=teacher, title=lesson["title"], ice=ice_servers(), me=g.user["id"])


@bp.post("/lessons/<int:lesson_id>/poll")
@login_required
def poll(lesson_id):
    _, teacher = access(lesson_id)
    data = body()
    peer = str(data.get("peer", ""))[:32]
    require(peer, "Missing connection id.")
    result = room.beat(lesson_id, g.user, peer, teacher, bool(data.get("hand")),
                       integer(data, "ack") if "ack" in data else 0, str(data.get("version", "")))
    require(result, "You joined this class from another tab or device.", 410)
    credit, snapshot = result
    if credit:
        run("UPDATE bookings SET seconds=seconds+? WHERE lesson_id=? AND user_id=?", credit, lesson_id, g.user["id"])
    if teacher and isinstance(data.get("quality"), list):
        quality.record(lesson_id, data["quality"])
    after = integer(data, "after") if "after" in data else 0
    snapshot["chat"] = many("""SELECT c.id, c.body, u.name FROM chat c JOIN users u ON u.id=c.user_id
        WHERE c.lesson_id=? AND c.id>? ORDER BY c.id LIMIT 50""", lesson_id, after)
    return jsonify(snapshot)


@bp.post("/lessons/<int:lesson_id>/signal")
@login_required
def signal(lesson_id):
    access(lesson_id)
    data = body()
    payload = data.get("data")
    require(isinstance(payload, dict) and len(str(payload)) < 60_000, "Invalid signal.")
    return jsonify(sent=room.send(lesson_id, g.user["id"], integer(data, "to"), payload,
                                  str(data.get("id", ""))[:40]))


@bp.post("/lessons/<int:lesson_id>/chat")
@login_required
def chat(lesson_id):
    access(lesson_id)
    data = body()
    # The nonce makes a resend after a dropped connection harmless.
    run("INSERT OR IGNORE INTO chat(lesson_id,user_id,body,created_at,nonce) VALUES (?,?,?,?,?)",
        lesson_id, g.user["id"], text(data, "body", "Message", hi=1000), now(),
        str(data.get("nonce", ""))[:40] or None)
    return jsonify(ok=True), 201


@bp.post("/lessons/<int:lesson_id>/leave")
@login_required
def leave(lesson_id):
    room.leave(lesson_id, g.user["id"], str(body().get("peer", "")))
    return jsonify(ok=True)
