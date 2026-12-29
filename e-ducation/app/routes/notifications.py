import json

from ..core.compat import Blueprint, g, jsonify

from ..db import many, run
from ..security import login_required
from ..validate import body, now

bp = Blueprint("notifications", __name__)


@bp.get("/notifications")
@login_required
def listing():
    rows = many("SELECT id, kind, params, link, created_at, read_at FROM notifications WHERE user_id=? ORDER BY id DESC LIMIT 50", g.user["id"])
    for r in rows:
        r["params"] = json.loads(r["params"])
    return jsonify(rows)


@bp.post("/notifications/read")
@login_required
def mark_read():
    ids = body().get("ids")
    if ids == "all":
        run("UPDATE notifications SET read_at=? WHERE user_id=? AND read_at IS NULL", now(), g.user["id"])
    elif isinstance(ids, list):
        for i in ids[:100]:
            run("UPDATE notifications SET read_at=? WHERE id=? AND user_id=? AND read_at IS NULL", now(), int(i), g.user["id"])
    return jsonify(ok=True)
