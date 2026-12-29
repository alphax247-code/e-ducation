"""Forum moderation for support and management."""
from ..core.compat import Blueprint, g, jsonify

from ..db import many, one, run
from ..errors import require
from ..staffsec import audit, staff_required
from ..validate import body, now, text

bp = Blueprint("staff_forum", __name__)


@bp.get("/staff/forum/reports")
@staff_required("support", "management", write=False)
def reports():
    return jsonify(many("""SELECT r.id, r.reason, r.created_at, r.status, p.id AS post_id, p.thread_id, p.hidden, substr(p.body,1,300) AS excerpt,
        u.name AS author, ru.name AS reporter, (SELECT COUNT(*) FROM forum_reports x WHERE x.post_id=p.id) AS report_count
        FROM forum_reports r JOIN forum_posts p ON p.id=r.post_id JOIN users u ON u.id=p.user_id JOIN users ru ON ru.id=r.user_id
        WHERE r.status='open' ORDER BY report_count DESC, r.created_at LIMIT 100"""))


@bp.post("/staff/forum/posts/<int:post_id>/hide")
@staff_required("support", "management")
def hide(post_id):
    require(one("SELECT 1 FROM forum_posts WHERE id=?", post_id), "Post not found.", 404)
    hidden = 0 if body().get("hidden") is False else 1
    run("UPDATE forum_posts SET hidden=? WHERE id=?", hidden, post_id)
    run("UPDATE forum_reports SET status='done' WHERE post_id=?", post_id)
    audit("forum.hide" if hidden else "forum.unhide", post_id, text(body(), "note", lo=0, hi=300))
    return jsonify(ok=True)


@bp.post("/staff/forum/reports/<int:report_id>/dismiss")
@staff_required("support", "management")
def dismiss(report_id):
    run("UPDATE forum_reports SET status='dismissed' WHERE id=?", report_id)
    audit("forum.dismiss", report_id)
    return jsonify(ok=True)


@bp.post("/staff/forum/threads/<int:thread_id>/flags")
@staff_required("support", "management")
def flags(thread_id):
    require(one("SELECT 1 FROM forum_threads WHERE id=?", thread_id), "Discussion not found.", 404)
    data = body()
    for f in ("pinned", "locked", "hidden"):
        if f in data:
            run(f"UPDATE forum_threads SET {f}=? WHERE id=?", 1 if data[f] else 0, thread_id)
            audit(f"forum.{f}", thread_id, data[f])
    return jsonify(ok=True)
