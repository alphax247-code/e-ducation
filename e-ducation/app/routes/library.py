"""Central library: year > category > subject > author, then relevance (how sought-after a work is)."""
from datetime import datetime

from ..core.compat import Blueprint, current_app, g, jsonify, request

from ..db import many, one, run, tx
from ..errors import require
from ..security import login_required
from ..services import files, rights, schools as S
from ..validate import body, integer, now, text

bp = Blueprint("library", __name__)
RIGHTS = ("own", "public_domain", "open_licence", "permission")

_ITEMS = """SELECT i.id, i.collection, i.title, i.author, i.year, i.category, i.subject, i.description,
 i.rights, i.school_id, i.price_cents, i.rights_class, i.pricing, i.disputed, i.holder_id, i.holder_percent, i.uploader_id,
 (SELECT name FROM rights_holders h WHERE h.id=i.holder_id) AS holder, f.ext, f.size, COALESCE(d.n,0) AS relevance
 FROM library_items i JOIN files f ON f.id=i.file_id
 LEFT JOIN (SELECT item_id, COUNT(*) AS n FROM library_demand GROUP BY item_id) d ON d.item_id=i.id
 WHERE i.removed=0"""
SHELF_ORDER = " ORDER BY i.year DESC, i.category, i.subject COLLATE NOCASE, i.author COLLATE NOCASE, relevance DESC, i.title"
DEMAND_ORDER = " ORDER BY relevance DESC, i.year DESC, i.title"


def _today():
    return datetime.now(current_app.config["TIMEZONE"]).date().isoformat()


def _wanted(item_id, kind):
    run("INSERT OR IGNORE INTO library_demand VALUES (?,?,?,?)", item_id, g.user["id"], _today(), kind)


def _visible():
    """A school's own works are for its members. Outsiders see them only when the school has put a price on them."""
    return ("""(i.school_id IS NULL OR i.school_id IN (SELECT school_id FROM school_members WHERE user_id=? AND status='active')
               OR (i.rights_class='original' AND i.pricing='approved' AND i.price_cents>0 AND i.disputed=0))""", [g.user["id"]])


def _item(item_id):
    clause, args = _visible()
    row = one(_ITEMS + " AND i.id=? AND " + clause, item_id, *args)
    require(row, "This work is not in the library.", 404)
    return row


def _shown(row):
    """What a reader sees: the price only when it is really for sale, and whether they already have it."""
    out = dict(row)
    for_sale = rights.sellable(row)
    out["for_sale"] = for_sale
    out["owned"] = rights.owns(g.user["id"], row)
    out["mine"] = row["uploader_id"] == g.user["id"]
    out["price_cents"] = row["price_cents"] if for_sale or out["mine"] else 0
    if not out["mine"]:
        out.pop("pricing"), out.pop("holder_percent")
    out["review"] = (one("SELECT kind,status,note FROM rights_reviews WHERE item_id=? AND requested_by=? ORDER BY id DESC LIMIT 1",
                         row["id"], g.user["id"]) if out["mine"] else None)
    out["school"] = bool(row["school_id"])
    out.pop("uploader_id"), out.pop("holder_id"), out.pop("disputed"), out.pop("school_id")
    return out


@bp.get("/library")
@login_required
def browse():
    args = request.args
    clause, params = _visible()
    sql, params = _ITEMS + " AND " + clause, list(params)
    for key in ("year", "category", "subject", "author", "collection"):
        if args.get(key):
            sql += f" AND i.{key}=?"
            params.append(args[key])
    q = args.get("q", "").strip()
    if q:
        sql += " AND (i.title LIKE ? OR i.author LIKE ? OR i.subject LIKE ? OR i.description LIKE ?)"
        params += [f"%{q}%"] * 4
    sql += DEMAND_ORDER if args.get("sort") == "demand" else SHELF_ORDER
    facets = {k: sorted({r[k] for r in many(f"SELECT DISTINCT i.{k} FROM library_items i WHERE i.removed=0 AND {clause} ORDER BY i.{k}", *params[:1])})
              for k in ("year", "category", "subject", "author")}
    return jsonify(items=[_shown(r) for r in many(sql + " LIMIT 300", *params)], facets=facets)


@bp.post("/library")
@login_required
def upload():
    data = body()
    collection = data.get("collection")
    require(collection in ("original", "publication"), "Choose a collection.")
    declared = "own" if collection == "original" else data.get("rights")
    require(declared in RIGHTS, "Say why you are allowed to share this work.")
    require(data.get("declare") == "yes", "Confirm the rights declaration.")
    category = data.get("category")
    require(category in current_app.config["CATEGORIES"], "Choose a category from the list.")
    author = g.user["name"] if collection == "original" else text(data, "author", lo=2, hi=120)
    year = integer(data, "year", "Year", 1000, datetime.now().year + 1)
    values = (text(data, "title", lo=2, hi=200), author, year, category, text(data, "subject", lo=2, hi=80),
              text(data, "description", lo=0, hi=2000), declared, now())
    school_id = None
    if data.get("school_id"):
        school, member = S.require_member(integer(data, "school_id", "School", 1), g.user["id"])
        S.require_certified(school)
        require(member["role"] != "student", "Students share work through their classes, not the school library.", 403)
        school_id = school["id"]
    with tx():
        file_id = files.save(request.files.get("file"), g.user["id"])
        sha = one("SELECT sha256 FROM files WHERE id=?", file_id)["sha256"]
        if one("SELECT 1 FROM library_items i JOIN files f ON f.id=i.file_id WHERE f.sha256=?", sha):
            files.discard(file_id)
            require(False, "This exact file is already catalogued.", 409)
        # Only the uploader's own work can ever earn. Everything else starts as a free third-party work.
        item = run("""INSERT INTO library_items(file_id,uploader_id,collection,title,author,year,category,subject,
            description,rights,created_at,rights_class,school_id) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            file_id, g.user["id"], collection, *values, "original" if collection == "original" else "third_party", school_id).lastrowid
    return jsonify(id=item), 201


@bp.get("/library/<int:item_id>")
@login_required
def open_item(item_id):
    _wanted(item_id, "open")
    return jsonify(_shown(_item(item_id)))


@bp.get("/library/<int:item_id>/download")
@login_required
def download(item_id):
    item = _item(item_id)
    require(rights.owns(g.user["id"], item), "Buy this work to download it.", 402)
    _wanted(item_id, "download")
    return files.download(one("""SELECT f.* FROM library_items i JOIN files f ON f.id=i.file_id
                                 WHERE i.id=?""", item_id))


@bp.post("/library/<int:item_id>/report")
@login_required
def report(item_id):
    _item(item_id)
    run("INSERT INTO reports(item_id,user_id,reason,created_at) VALUES (?,?,?,?)",
        item_id, g.user["id"], text(body(), "reason", lo=5, hi=1000), now())
    return jsonify(ok=True), 201


@bp.post("/library/<int:item_id>/buy")
@login_required
def buy(item_id):
    item = _item(item_id)
    with tx():
        sale = rights.sell(g.user, item)
    _wanted(item_id, "buy")
    return jsonify(ok=True, sale=sale)


@bp.post("/library/<int:item_id>/price")
@login_required
def set_price(item_id):
    """The author prices their own work. Third-party works cannot be priced by anyone but staff, and only with a rights holder."""
    item = _item(item_id)
    require(item["uploader_id"] == g.user["id"], "Only the author can price a work.", 403)
    require(not item["school_id"], "A school's director sets the price of the school's works.", 403)
    require(item["rights_class"] in ("original", "translation"),
            "Only your own work or a verified translation can be sold. Works by other authors are free in the library.", 403)
    data = body()
    price = round(float(data.get("price") or 0) * 100)
    if price == 0:
        run("UPDATE library_items SET price_cents=0, pricing='none' WHERE id=?", item_id)
        return jsonify(status="free")
    rights.check_price(price)
    require(not item["disputed"], "This work is under review and cannot be sold now.", 409)
    require(item["pricing"] != "pending", "Your last price is still being reviewed.", 409)
    with tx():
        if rights.trusted_author(g.user["id"]):
            run("UPDATE library_items SET price_cents=?, pricing='approved' WHERE id=?", price, item_id)
            run("""INSERT INTO rights_reviews(item_id,kind,requested_by,price_cents,status,decided_at,note,created_at)
                   VALUES (?,?,?,?,'approved',?,?,?)""", item_id, "price", g.user["id"], price, now(), "Automatic: author has approved prices", now())
            return jsonify(status="on_sale")
        run("UPDATE library_items SET price_cents=?, pricing='pending' WHERE id=?", price, item_id)
        run("INSERT INTO rights_reviews(item_id,kind,requested_by,price_cents,created_at) VALUES (?,?,?,?,?)", item_id, "price", g.user["id"], price, now())
    return jsonify(status="in_review"), 202


@bp.post("/library/<int:item_id>/translation")
@login_required
def claim_translation(item_id):
    """A person who translated a work asks staff to verify it, so that they may earn from it."""
    item = _item(item_id)
    require(item["uploader_id"] == g.user["id"], "Only the person who uploaded it can claim a translation.", 403)
    require(item["rights_class"] == "third_party", "This work is already classified.", 409)
    require(not one("SELECT 1 FROM rights_reviews WHERE item_id=? AND kind='translation' AND status='pending'", item_id), "A review is already open.", 409)
    data = body()
    require(data.get("declare") == "yes", "Confirm that you made this translation yourself.")
    run("""INSERT INTO rights_reviews(item_id,kind,requested_by,source_work,source_language,evidence,created_at) VALUES (?,?,?,?,?,?,?)""",
        item_id, "translation", g.user["id"], text(data, "source_work", "Original work (title, author, year)", lo=5, hi=300),
        text(data, "source_language", "Original language", lo=2, hi=40), text(data, "evidence", "How we can check it", lo=20, hi=2000), now())
    return jsonify(ok=True), 201
