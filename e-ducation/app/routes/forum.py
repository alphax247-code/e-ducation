"""Community forum: categories -> threads -> posts. Posts can quote earlier posts and cite members or outside people."""
import re

from ..core.compat import Blueprint, g, jsonify, request

from ..db import many, one, run, tx
from ..errors import require
from ..security import login_required, record_failure, throttle
from ..services import inform
from ..validate import body, integer, now, text

bp = Blueprint("forum", __name__)
PAGE = 25
MAX_CITES = 5


def _clean_cites(raw):
    require(isinstance(raw or [], list) and len(raw or []) <= MAX_CITES, f"A post can cite up to {MAX_CITES} people.")
    out = []
    for i, c in enumerate(raw or [], 1):
        require(isinstance(c, dict), f"Citation {i} is invalid.")
        kind = c.get("kind")
        quote = text(c, "quote", f"Citation {i} quote", lo=0, hi=500)
        if kind == "member":
            user = one("SELECT id, name FROM users WHERE id=? AND suspended=0", c.get("user_id") if isinstance(c.get("user_id"), int) else -1)
            require(user, f"Citation {i}: that member does not exist.")
            out.append(("member", user["id"], user["name"], "", quote, ""))
        elif kind == "external":
            url = text(c, "source_url", f"Citation {i} link", lo=0, hi=300)
            require(not url or re.match(r"^https?://[^\s]+$", url), f"Citation {i}: the link must start with http:// or https://.")
            out.append(("external", None, text(c, "name", f"Citation {i} name", lo=2, hi=80),
                        text(c, "detail", f"Citation {i} detail", lo=0, hi=120), quote, url))
        else:
            require(False, f"Citation {i}: choose a member or someone outside e-Ducation.")
    return out


def _post_row(r):
    if r["hidden"]:
        r = {**r, "body": "", "quote_text": None}
    return r


def _add_post(thread, data):
    me = g.user["id"]
    throttle(f"post:{me}", limit=8, window=600)
    record_failure(f"post:{me}")
    content = text(data, "body", "Your post", lo=2, hi=5000)
    cites = _clean_cites(data.get("citations"))
    quote_id, quote_text = None, None
    if data.get("quote_post_id"):
        q = one("SELECT p.id, p.body, p.hidden, u.name FROM forum_posts p JOIN users u ON u.id=p.user_id WHERE p.id=? AND p.thread_id=?",
                integer(data, "quote_post_id"), thread["id"])
        require(q and not q["hidden"], "The post you are quoting is not available.")
        quote_id, quote_text = q["id"], q["body"][:300]
    nonce = str(data.get("nonce") or "")[:40] or None
    if nonce:
        dup = one("SELECT id FROM forum_posts WHERE user_id=? AND nonce=?", me, nonce)
        if dup:
            return dup["id"]
    pid = run("INSERT INTO forum_posts(thread_id,user_id,body,quote_post_id,quote_text,created_at,nonce) VALUES (?,?,?,?,?,?,?)",
              thread["id"], me, content, quote_id, quote_text, now(), nonce).lastrowid
    for kind, uid, name, detail, quote, url in cites:
        run("INSERT INTO forum_citations(post_id,kind,user_id,name,detail,quote,source_url) VALUES (?,?,?,?,?,?,?)", pid, kind, uid, name, detail, quote, url)
    run("UPDATE forum_threads SET last_post_at=?, post_count=post_count+1 WHERE id=?", now(), thread["id"])
    told = set()
    for kind, uid, *_ in cites:
        if kind == "member" and uid != me and uid not in told:
            told.add(uid)
            inform.tell(uid, "forum_cited", {"by": g.user["name"], "thread": thread["title"]}, f"#/forum/{thread['id']}")
    if quote_id:
        owner = one("SELECT user_id FROM forum_posts WHERE id=?", quote_id)["user_id"]
        if owner != me and owner not in told:
            inform.tell(owner, "forum_quoted", {"by": g.user["name"], "thread": thread["title"]}, f"#/forum/{thread['id']}")
    return pid


@bp.get("/forum/categories")
def categories():
    return jsonify(many("""SELECT c.id, c.slug, COUNT(t.id) AS threads, MAX(t.last_post_at) AS last_post_at
        FROM forum_categories c LEFT JOIN forum_threads t ON t.category_id=c.id AND t.hidden=0 GROUP BY c.id ORDER BY c.position"""))


@bp.get("/forum/threads")
def threads():
    slug = request.args.get("category", "")
    page = max(1, int(request.args.get("page", 1) or 1))
    sql = """SELECT t.id, t.title, t.created_at, t.last_post_at, t.pinned, t.locked, t.post_count, u.name AS author, c.slug AS category
             FROM forum_threads t JOIN users u ON u.id=t.user_id JOIN forum_categories c ON c.id=t.category_id WHERE t.hidden=0"""
    args = []
    if slug:
        require(one("SELECT 1 FROM forum_categories WHERE slug=?", slug), "Unknown topic.", 404)
        sql += " AND c.slug=?"
        args.append(slug)
    q = (request.args.get("q") or "").strip()
    if q:
        sql += " AND t.title LIKE ? ESCAPE '\\'"
        args.append("%" + q.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%")
    rows = many(sql + " ORDER BY t.pinned DESC, t.last_post_at DESC LIMIT ? OFFSET ?", *args, PAGE + 1, (page - 1) * PAGE)
    return jsonify(threads=rows[:PAGE], more=len(rows) > PAGE)


@bp.post("/forum/threads")
@login_required
def new_thread():
    data = body()
    cat = one("SELECT id FROM forum_categories WHERE slug=?", str(data.get("category", "")))
    require(cat, "Pick a topic for your discussion.")
    title = text(data, "title", lo=8, hi=140)
    throttle(f"thread:{g.user['id']}", limit=4, window=3600)
    record_failure(f"thread:{g.user['id']}")
    with tx():
        tid = run("INSERT INTO forum_threads(category_id,user_id,title,created_at,last_post_at) VALUES (?,?,?,?,?)",
                  cat["id"], g.user["id"], title, now(), now()).lastrowid
        _add_post({"id": tid, "title": title}, {**data, "quote_post_id": None})
    return jsonify(id=tid), 201


@bp.get("/forum/threads/<int:thread_id>")
def thread(thread_id):
    t = one("""SELECT t.*, u.name AS author, c.slug AS category FROM forum_threads t JOIN users u ON u.id=t.user_id
               JOIN forum_categories c ON c.id=t.category_id WHERE t.id=? AND t.hidden=0""", thread_id)
    require(t, "Discussion not found.", 404)
    page = max(1, int(request.args.get("page", 1) or 1))
    per = 40
    posts = many("""SELECT p.id, p.body, p.created_at, p.edited_at, p.hidden, p.quote_post_id, p.quote_text, p.user_id, u.name AS author,
                    qu.name AS quote_author FROM forum_posts p JOIN users u ON u.id=p.user_id
                    LEFT JOIN forum_posts qp ON qp.id=p.quote_post_id LEFT JOIN users qu ON qu.id=qp.user_id
                    WHERE p.thread_id=? ORDER BY p.id LIMIT ? OFFSET ?""", thread_id, per, (page - 1) * per)
    ids = [p["id"] for p in posts]
    cites = many(f"SELECT post_id, kind, user_id, name, detail, quote, source_url FROM forum_citations WHERE post_id IN ({','.join('?' * len(ids)) or 'NULL'})", *ids)
    for p in posts:
        p["citations"] = [] if p["hidden"] else [c for c in cites if c["post_id"] == p["id"]]
        p["mine"] = bool(g.user and g.user["id"] == p["user_id"])
    posts = [_post_row(p) for p in posts]
    return jsonify(thread={k: t[k] for k in ("id", "title", "author", "category", "locked", "pinned", "created_at", "post_count")},
                   posts=posts, page=page, pages=max(1, -(-t["post_count"] // per)))


@bp.post("/forum/threads/<int:thread_id>/posts")
@login_required
def reply(thread_id):
    t = one("SELECT id, title, locked FROM forum_threads WHERE id=? AND hidden=0", thread_id)
    require(t, "Discussion not found.", 404)
    require(not t["locked"], "This discussion is closed to new replies.", 409)
    with tx():
        pid = _add_post(t, body())
    return jsonify(id=pid), 201


@bp.post("/forum/posts/<int:post_id>/edit")
@login_required
def edit(post_id):
    p = one("SELECT * FROM forum_posts WHERE id=?", post_id)
    require(p and p["user_id"] == g.user["id"] and not p["hidden"], "You can only edit your own posts.", 403)
    require(now() - p["created_at"] < 1800, "Posts can be edited for 30 minutes after they are sent.", 409)
    run("UPDATE forum_posts SET body=?, edited_at=? WHERE id=?", text(body(), "body", "Your post", lo=2, hi=5000), now(), post_id)
    return jsonify(ok=True)


@bp.post("/forum/posts/<int:post_id>/report")
@login_required
def report(post_id):
    require(one("SELECT 1 FROM forum_posts WHERE id=?", post_id), "Post not found.", 404)
    run("INSERT OR IGNORE INTO forum_reports(post_id,user_id,reason,created_at) VALUES (?,?,?,?)",
        post_id, g.user["id"], text(body(), "reason", "Reason", lo=3, hi=300), now())
    return jsonify(ok=True)


@bp.get("/forum/members")
@login_required
def find_members():
    q = (request.args.get("q") or "").strip()
    require(len(q) >= 2, "Type at least 2 letters.")
    like = q.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"
    return jsonify(many("SELECT id, name FROM users WHERE suspended=0 AND name LIKE ? ESCAPE '\\' ORDER BY name LIMIT 8", like))
