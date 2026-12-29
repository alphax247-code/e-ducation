"""Rights desk: price and translation reviews, rights holders, classification, disputes, holder payouts."""
from ..core.compat import Blueprint, current_app, g, jsonify, send_file

from ..db import many, one, run, tx
from ..errors import require
from ..services import files, ledger, rights
from ..staffsec import audit, staff_required
from ..validate import body, integer, now, text

bp = Blueprint("staff_rights", __name__)
DESK = ("support", "management")
KINDS = ("author", "publisher", "estate", "agency")


@bp.get("/staff/rights")
@staff_required(*DESK, write=False)
def overview():
    return jsonify(
        reviews=many("""SELECT r.*, i.title, i.author, i.rights_class, i.holder_id, u.name AS requester FROM rights_reviews r
                        JOIN library_items i ON i.id=r.item_id JOIN users u ON u.id=r.requested_by
                        WHERE r.status='pending' ORDER BY r.id"""),
        holders=many("""SELECT h.*, (SELECT COALESCE(SUM(amount),0) FROM ledger_entries WHERE account='holder:'||h.id AND unit='CR') AS balance
                        FROM rights_holders h ORDER BY h.active DESC, h.name"""),
        payouts=many("""SELECT p.*, h.name FROM holder_payouts p JOIN rights_holders h ON h.id=p.holder_id
                        WHERE p.status='pending' ORDER BY p.id"""),
        disputed=many("SELECT id,title,uploader_id,rights_class FROM library_items WHERE disputed=1"))


@bp.get("/staff/rights/<int:review_id>/file")
@staff_required(*DESK, write=False)
def review_file(review_id):
    r = one("""SELECT f.* FROM rights_reviews r JOIN library_items i ON i.id=r.item_id JOIN files f ON f.id=i.file_id WHERE r.id=?""", review_id)
    require(r, "Review not found.", 404)
    return files.download(r)


@bp.post("/staff/rights/<int:review_id>")
@staff_required(*DESK)
def decide(review_id):
    data = body()
    approve = data.get("decision") == "approve"
    require(data.get("decision") in ("approve", "reject"), "Choose approve or reject.")
    note = text(data, "note", "Note", lo=0 if approve else 5, hi=500)
    with tx():
        r = one("SELECT * FROM rights_reviews WHERE id=? AND status='pending'", review_id)
        require(r, "This review is closed.", 409)
        item = one("SELECT * FROM library_items WHERE id=?", r["item_id"])
        if approve and r["kind"] == "price":
            require(item["rights_class"] in ("original", "translation"), "This work can no longer be priced by its author.", 409)
            run("UPDATE library_items SET price_cents=?, pricing='approved' WHERE id=?", r["price_cents"], item["id"])
        elif approve:
            require(item["rights_class"] == "third_party", "This work is already classified.", 409)
            holder_id, pct = None, 0
            if data.get("holder_id"):       # the source is still under copyright: its holder takes a share
                h = one("SELECT * FROM rights_holders WHERE id=? AND active=1", integer(data, "holder_id"))
                require(h, "Choose an active rights holder.")
                holder_id = h["id"]
                pct = integer(data, "holder_percent", "Holder share", 1, 100) if data.get("holder_percent") else current_app.config["LIBRARY_TRANSLATION_HOLDER_PERCENT"]
            run("UPDATE library_items SET rights_class='translation', holder_id=?, holder_percent=? WHERE id=?", holder_id, pct, item["id"])
        elif r["kind"] == "price":
            run("UPDATE library_items SET price_cents=0, pricing='none' WHERE id=?", item["id"])
        run("UPDATE rights_reviews SET status=?, decided_by=?, decided_at=?, note=? WHERE id=?",
            "approved" if approve else "rejected", g.staff["id"], now(), note, review_id)
    audit(f"rights_{r['kind']}_{'approved' if approve else 'rejected'}", f"item {r['item_id']}", note)
    return jsonify(ok=True)


@bp.post("/staff/rights/holders")
@staff_required(*DESK)
def add_holder():
    data = body()
    require(data.get("kind") in KINDS, "Choose the kind of rights holder.")
    hid = run("""INSERT INTO rights_holders(name,kind,contact,country,agreement,destination,created_by,created_at) VALUES (?,?,?,?,?,?,?,?)""",
              text(data, "name", "Name", hi=120), data["kind"], text(data, "contact", "Contact", lo=0, hi=200),
              text(data, "country", "Country", lo=0, hi=60), text(data, "agreement", "Agreement reference", lo=3, hi=300),
              text(data, "destination", "Where to pay", lo=0, hi=200), g.staff["id"], now()).lastrowid
    audit("holder_added", f"holder {hid}", data["name"])
    return jsonify(id=hid), 201


@bp.post("/staff/rights/holders/<int:hid>/active")
@staff_required(*DESK)
def holder_active(hid):
    on = 1 if body().get("active") else 0
    require(one("SELECT 1 FROM rights_holders WHERE id=?", hid), "Holder not found.", 404)
    run("UPDATE rights_holders SET active=? WHERE id=?", on, hid)
    if not on:   # nothing can be sold in their name while the agreement is off
        run("UPDATE library_items SET disputed=1 WHERE holder_id=? AND rights_class='rights_bound'", hid)
    audit("holder_active" if on else "holder_stopped", f"holder {hid}")
    return jsonify(ok=True)


@bp.post("/staff/library/<int:item_id>/classify")
@staff_required(*DESK)
def classify(item_id):
    """Staff decide who the work belongs to. This is the only way a work becomes rights_bound."""
    data = body()
    kind = data.get("rights_class")
    require(kind in ("rights_bound", "third_party"), "Choose rights-bound or third-party.")
    note = text(data, "note", "Reason", lo=5, hi=500)
    with tx():
        item = one("SELECT * FROM library_items WHERE id=?", item_id)
        require(item, "Work not found.", 404)
        clawed = 0
        if kind == "third_party":
            run("UPDATE library_items SET rights_class='third_party', price_cents=0, pricing='none', holder_id=NULL, holder_percent=0, disputed=0 WHERE id=?", item_id)
        else:
            h = one("SELECT * FROM rights_holders WHERE id=? AND active=1", integer(data, "holder_id", "Rights holder", 1))
            require(h, "Choose an active rights holder.")
            price = round(float(data.get("price") or 0) * 100)
            rights.check_price(price)
            pct = integer(data, "holder_percent", "Holder share", 1, 100) if data.get("holder_percent") else 100
            run("""UPDATE library_items SET rights_class='rights_bound', price_cents=?, pricing='approved', holder_id=?, holder_percent=?, disputed=0
                   WHERE id=?""", price, h["id"], pct, item_id)
            if data.get("claw_back") and item["uploader_id"]:
                # earlier sales credited the uploader for a work that was not theirs: pass it on to the holder, as far as it is still there
                earned = one("SELECT COALESCE(SUM(author_cents),0) n FROM library_sales WHERE item_id=? AND author_id=?", item_id, item["uploader_id"])["n"]
                clawed = min(earned, max(0, ledger.balance(ledger.earnings(item["uploader_id"]))))
                if clawed:
                    ledger.move("rights_claim", "Earnings from a work that is not yours", ledger.earnings(item["uploader_id"]), ledger.holder(h["id"]),
                                clawed, f"claw:{item_id}")
    audit("library_classified", f"item {item_id}", f"{kind}: {note}" + (f" (moved {clawed / 100:.2f} credits)" if clawed else ""))
    return jsonify(ok=True, moved_cents=clawed)


@bp.post("/staff/library/<int:item_id>/dispute")
@staff_required(*DESK)
def dispute(item_id):
    """Pause sales while a complaint is looked at, or lift the pause."""
    on = 1 if body().get("disputed") else 0
    require(one("SELECT 1 FROM library_items WHERE id=?", item_id), "Work not found.", 404)
    run("UPDATE library_items SET disputed=? WHERE id=?", on, item_id)
    audit("library_disputed" if on else "library_cleared", f"item {item_id}")
    return jsonify(ok=True)


@bp.post("/staff/rights/holders/<int:hid>/payout")
@staff_required("management")
def holder_payout(hid):
    h = one("SELECT * FROM rights_holders WHERE id=? AND active=1", hid)
    require(h, "Choose an active rights holder.", 404)
    require(h["destination"], "Add where to pay this holder first.")
    amount = integer(body(), "credits", "Credits", 1) * 100
    require(amount >= current_app.config["MIN_PAYOUT_CENTS"], "That is below the smallest payout.")
    with tx():
        require(ledger.balance(ledger.holder(hid)) >= amount, "That is more than the holder is owed.", 402)
        ledger.move("holder_payout", "Rights holder payout requested", ledger.holder(hid), ledger.holder_payout(hid), amount)
        pid = run("""INSERT INTO holder_payouts(holder_id,credits_cents,mzn_cents,destination,requested_by,created_at) VALUES (?,?,?,?,?,?)""",
                  hid, amount, ledger.credits_to_mzn(amount), h["destination"], g.staff["id"], now()).lastrowid
    audit("holder_payout_requested", f"holder {hid}", f"{amount / 100:.2f} credits")
    return jsonify(id=pid), 201


@bp.post("/staff/rights/payouts/<int:pid>")
@staff_required("management")
def holder_payout_decide(pid):
    data = body()
    require(data.get("decision") in ("paid", "rejected"), "Choose paid or rejected.")
    paid = data["decision"] == "paid"
    with tx():
        p = one("SELECT * FROM holder_payouts WHERE id=? AND status='pending'", pid)
        require(p, "This payout is closed.", 409)
        ledger.move("holder_payout", "Rights holder paid" if paid else "Rights holder payout returned", ledger.holder_payout(p["holder_id"]),
                    ledger.EXTERNAL if paid else ledger.holder(p["holder_id"]), p["credits_cents"], f"holderpay:{pid}")
        run("UPDATE holder_payouts SET status=?, note=?, paid_at=? WHERE id=?", data["decision"], text(data, "note", "Note", lo=0, hi=300),
            now() if paid else None, pid)
    audit("holder_payout_" + data["decision"], f"holder payout {pid}", f"{p['mzn_cents'] / 100:.2f} MZN")
    return jsonify(ok=True)
