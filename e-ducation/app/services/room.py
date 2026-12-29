"""In-memory live-room state: who is connected and the WebRTC messages waiting for them.

Built for weak connections:
* messages stay queued until the receiver acknowledges them, so a lost response loses nothing;
* a resent message is recognised by its id and queued only once;
* a tab that fell silent can simply poll again and carry on with the same peer id.
Single-process by design, so no message broker is needed.
"""
import hashlib
import json
import threading
import time

STALE_AFTER = 30
_rooms, _lock = {}, threading.Lock()


def _room(lesson_id):
    return _rooms.setdefault(lesson_id, {"peers": {}, "latest": {}, "queues": {}, "seen_ids": {},
                                         "next_id": 1, "recording": False})


def _prune(room):
    cutoff = time.monotonic() - STALE_AFTER
    for uid in [u for u, p in room["peers"].items() if p["seen"] < cutoff]:
        del room["peers"][uid]


def _enter(room, user, peer_id, is_teacher):
    room["peers"][user["id"]] = {"peer": peer_id, "name": user["name"], "teacher": is_teacher,
                                 "seen": time.monotonic(), "tick": None, "hand": False}


def join(lesson_id, user, peer_id, is_teacher):
    """A fresh join (new tab or reload) replaces any earlier one."""
    with _lock:
        room = _room(lesson_id)
        _prune(room)
        _enter(room, user, peer_id, is_teacher)
        room["latest"][user["id"]] = peer_id
        room["queues"][user["id"]] = []


def beat(lesson_id, user, peer_id, is_teacher, hand=False, ack=0, version=""):
    """Returns (seconds to credit this student, snapshot), or None if another tab took over."""
    with _lock:
        room = _room(lesson_id)
        _prune(room)
        uid = user["id"]
        if room["latest"].setdefault(uid, peer_id) != peer_id:
            return None
        if uid not in room["peers"]:  # back after a connection gap
            _enter(room, user, peer_id, is_teacher)
        me = room["peers"][uid]
        current = time.monotonic()
        me["seen"], me["hand"] = current, hand
        teacher = next((p for p in room["peers"].values() if p["teacher"]), None)
        credit = 0
        if not me["teacher"]:
            # Time only counts while the teacher is in the room too.
            if teacher:
                if me["tick"] is not None:
                    credit = int(current - me["tick"])
                    me["tick"] += credit
                else:
                    me["tick"] = current
            else:
                me["tick"] = None
        queue = [m for m in room["queues"].get(uid, []) if m["id"] > ack]
        room["queues"][uid] = queue
        people = [{"id": u, "peer": p["peer"], "name": p["name"], "teacher": p["teacher"], "hand": p["hand"]}
                  for u, p in sorted(room["peers"].items())]
        digest = hashlib.sha1(json.dumps(people).encode()).hexdigest()[:10]
        return credit, {"people": None if digest == version else people, "version": digest,
                        "signals": list(queue), "recording": room["recording"]}


def send(lesson_id, sender_id, target_id, payload, message_id=""):
    with _lock:
        room = _room(lesson_id)
        sender, target = room["peers"].get(sender_id), room["peers"].get(target_id)
        # Media negotiation is teacher <-> student only.
        if not sender or not target or sender["teacher"] == target["teacher"]:
            return False
        seen = room["seen_ids"].setdefault(sender_id, {})
        key = (sender["peer"], message_id)
        if message_id and key in seen:
            return True
        queue = room["queues"].setdefault(target_id, [])
        if len(queue) >= 500:
            return False
        queue.append({"id": room["next_id"], "from": sender_id, "peer": sender["peer"], "data": payload})
        room["next_id"] += 1
        if message_id:
            seen[key] = True
            while len(seen) > 1000:
                del seen[next(iter(seen))]
        return True


def set_recording(lesson_id, active):
    with _lock:
        _room(lesson_id)["recording"] = active


def leave(lesson_id, user_id, peer_id):
    with _lock:
        room = _room(lesson_id)
        if room["peers"].get(user_id, {}).get("peer") == peer_id:
            del room["peers"][user_id]
            room["queues"].pop(user_id, None)


def drop(lesson_id):
    with _lock:
        _rooms.pop(lesson_id, None)


def summary():
    with _lock:
        for room in _rooms.values():
            _prune(room)
        live = [r for r in _rooms.values() if r["peers"]]
        return {"rooms": len(live), "people": sum(len(r["peers"]) for r in live)}
