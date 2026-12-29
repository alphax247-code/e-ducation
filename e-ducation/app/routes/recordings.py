"""Lesson recordings: chunked upload from the teacher's browser, paid-for playback."""
import os
import secrets

from ..core.compat import Blueprint, current_app, g, jsonify, request, send_file

from ..db import one, run, tx
from ..errors import require
from ..security import login_required
from ..services import ledger, room
from ..validate import integer, now
from .lessons import get_lesson, own_lesson

bp = Blueprint("recordings", __name__)
MAX_RECORDING = 2 * 1024 ** 3
UPLOAD_WINDOW = 48 * 3600


def _path(row):
    return os.path.join(current_app.config["DATA_DIR"], "recordings", row["stored"])


def _mine(recording_id):
    row = one("SELECT * FROM recordings WHERE id=?", recording_id)
    require(row, "Recording not found.", 404)
    own_lesson(row["lesson_id"])
    return row


@bp.post("/lessons/<int:lesson_id>/recordings")
@login_required
def begin(lesson_id):
    require(own_lesson(lesson_id)["status"] == "live", "Recording is only possible during a live lesson.", 409)
    rid = run("INSERT INTO recordings(lesson_id,stored,created_at) VALUES (?,?,?)",
              lesson_id, secrets.token_hex(16) + ".webm", now()).lastrowid
    room.set_recording(lesson_id, True)
    return jsonify(id=rid), 201


@bp.post("/recordings/<int:recording_id>/chunk")
@login_required
def chunk(recording_id):
    seq = integer(request.args, "seq")
    data = request.get_data()
    require(data, "Empty chunk.")
    with tx():
        row = _mine(recording_id)
        # Slow uplinks finish uploading after class, so the window stays open for two days.
        lesson = get_lesson(row["lesson_id"])
        require(row["status"] == "recording" and
                (lesson["status"] == "live" or now() - (lesson["ended_at"] or 0) < UPLOAD_WINDOW),
                "This recording is closed.", 409)
        if seq < row["next_seq"]:
            return jsonify(next=row["next_seq"])  # retry of a chunk we already have
        require(seq == row["next_seq"], "A chunk is missing.", 409)
        require(row["size"] + len(data) <= MAX_RECORDING, "Recording size limit reached.", 413)
        if seq == 0:
            require(data.startswith(b"\x1a\x45\xdf\xa3"), "Recordings must be WebM video.")
        with open(_path(row), "r+b" if seq else "wb") as fh:
            fh.seek(row["size"])
            fh.write(data)
        run("UPDATE recordings SET size=size+?, next_seq=next_seq+1 WHERE id=?", len(data), recording_id)
    return jsonify(next=seq + 1)


@bp.post("/recordings/<int:recording_id>/stopped")
@login_required
def stopped(recording_id):
    """Capture has stopped; parts may still be uploading."""
    room.set_recording(_mine(recording_id)["lesson_id"], False)
    return jsonify(ok=True)


@bp.post("/recordings/<int:recording_id>/finish")
@login_required
def finish(recording_id):
    row = _mine(recording_id)
    run("UPDATE recordings SET status='ready' WHERE id=?", recording_id)
    room.set_recording(row["lesson_id"], False)
    return jsonify(ok=True)


def _can_watch(row, lesson):
    uid = g.user["id"]
    return lesson["teacher_id"] == uid or bool(
        one("SELECT 1 FROM bookings WHERE lesson_id=? AND user_id=? AND status='charged'", lesson["id"], uid)
        or one("SELECT 1 FROM recording_unlocks WHERE recording_id=? AND user_id=?", row["id"], uid))


def _ready(recording_id):
    row = one("SELECT * FROM recordings WHERE id=? AND status='ready' AND size>0", recording_id)
    require(row, "Recording not available.", 404)
    return row, get_lesson(row["lesson_id"])


@bp.get("/recordings/<int:recording_id>")
@login_required
def info(recording_id):
    row, lesson = _ready(recording_id)
    return jsonify(title=lesson["title"], allowed=_can_watch(row, lesson), price=lesson["price_cents"])


@bp.post("/recordings/<int:recording_id>/unlock")
@login_required
def unlock(recording_id):
    uid = g.user["id"]
    with tx():
        row, lesson = _ready(recording_id)
        require(not _can_watch(row, lesson), "You can already watch this.", 409)
        ledger.charge(ledger.wallet(uid), lesson["teacher_id"], lesson["price_cents"],
                      f"Recording: {lesson['title']}", f"recording:{recording_id}:{uid}")
        run("INSERT INTO recording_unlocks VALUES (?,?)", recording_id, uid)
        run("INSERT OR IGNORE INTO enrollments VALUES (?,?,?)", lesson["course_id"], uid, now())
    return jsonify(ok=True)


@bp.get("/recordings/<int:recording_id>/video")
@login_required
def video(recording_id):
    row, lesson = _ready(recording_id)
    require(_can_watch(row, lesson), "Unlock this recording to watch it.", 403)
    return send_file(_path(row), mimetype="video/webm", conditional=True)
