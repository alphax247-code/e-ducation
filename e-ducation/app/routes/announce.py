"""Public announcements and the staff tools that publish them."""
from ..core.compat import Blueprint, current_app, g, jsonify, request

from ..db import many, one, run
from ..errors import require
from ..staffsec import audit, staff_required
from ..validate import body, now, text

bp = Blueprint("announce", __name__)


@bp.get("/announcements")
def public():
    lang = request.args.get("lang", "")
    rows = many("""SELECT id, title, body, language, pinned, created_at FROM announcements WHERE published=1
                   AND (language='all' OR language=?) ORDER BY pinned DESC, created_at DESC LIMIT 10""", lang)
    return jsonify(rows)


@bp.get("/staff/announcements")
@staff_required("support", "management", write=False)
def all_for_staff():
    return jsonify(many("SELECT a.*, s.name AS author FROM announcements a JOIN staff s ON s.id=a.staff_id ORDER BY a.created_at DESC LIMIT 100"))


def _fields(data):
    lang = data.get("language", "all")
    require(lang == "all" or lang in current_app.config["LANGUAGES"], "Pick a language or 'all'.")
    return text(data, "title", lo=4, hi=140), text(data, "body", lo=10, hi=3000), lang, 1 if data.get("pinned") else 0, 0 if data.get("published") is False else 1


@bp.post("/staff/announcements")
@staff_required("support", "management")
def create():
    title, content, lang, pinned, published = _fields(body())
    aid = run("INSERT INTO announcements(title,body,language,pinned,published,staff_id,created_at,updated_at) VALUES (?,?,?,?,?,?,?,?)",
              title, content, lang, pinned, published, g.staff["id"], now(), now()).lastrowid
    audit("announcement.create", aid, title)
    return jsonify(id=aid), 201


@bp.post("/staff/announcements/<int:aid>")
@staff_required("support", "management")
def update(aid):
    require(one("SELECT 1 FROM announcements WHERE id=?", aid), "Not found.", 404)
    title, content, lang, pinned, published = _fields(body())
    run("UPDATE announcements SET title=?, body=?, language=?, pinned=?, published=?, updated_at=? WHERE id=?", title, content, lang, pinned, published, now(), aid)
    audit("announcement.update", aid, title)
    return jsonify(ok=True)
