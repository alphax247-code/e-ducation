"""Who may earn from a library work, and who is owed what.

  original      made by the uploader (student or teacher work). The author earns, after review of the first prices.
  translation   the uploader's own translation, verified by staff. The translator earns; if the source is still under
                copyright, the rights holder takes a share too.
  rights_bound  a work whose copyright belongs to someone else who has an agreement with the school.
                Sold at a price staff set; the rights holder earns, the uploader earns nothing.
  third_party   anything else uploaded by someone who did not write it (a transcribed book, a scan, a public-domain text).
                Always free. Nobody earns from it. This is the default for every upload that is not the uploader's own.
"""
from ..core.compat import current_app

from ..db import many, one, run
from ..errors import require
from ..validate import now
from . import ledger

PAYABLE = ("original", "translation", "rights_bound")


def author_id(item):
    """The uploader is paid only for work they made (their own, or their verified translation)."""
    return item["uploader_id"] if item["rights_class"] in ("original", "translation") else None


def sellable(item):
    return (item["price_cents"] > 0 and item["pricing"] == "approved" and not item["disputed"]
            and item["rights_class"] in PAYABLE and not (item["rights_class"] == "rights_bound" and not item["holder_id"]))


def owns(user_id, item):
    if item.get("school_id") and one("SELECT 1 FROM school_members WHERE school_id=? AND user_id=? AND status='active'", item["school_id"], user_id):
        return True          # a school's library is free for the school
    if item["uploader_id"] == user_id or not sellable(item):
        return True
    return bool(one("SELECT 1 FROM library_access WHERE item_id=? AND user_id=?", item["id"], user_id))


def check_price(cents):
    cfg = current_app.config
    require(cents >= 100, "The smallest price is 1 credit.")
    require(cents <= cfg["LIBRARY_MAX_PRICE_CENTS"], "That price is above the highest allowed.")


def trusted_author(user_id):
    """Authors with a record of approved prices skip the review, so reviewers see the first few only."""
    need = current_app.config["LIBRARY_AUTO_APPROVE_AFTER"]
    done = one("""SELECT COUNT(*) n FROM rights_reviews WHERE requested_by=? AND kind='price' AND status='approved'""", user_id)["n"]
    upheld = one("""SELECT COUNT(*) n FROM library_items WHERE uploader_id=? AND disputed=1""", user_id)["n"]
    return need > 0 and done >= need and not upheld


def sell(buyer, item):
    """Charge the buyer and split the money. Returns the sale id."""
    require(item["uploader_id"] != buyer["id"], "This is your own work.", 409)
    require(sellable(item), "This work is free.", 409)
    require(not one("SELECT 1 FROM library_access WHERE item_id=? AND user_id=?", item["id"], buyer["id"]), "You already have this work.", 409)
    row = {**item, "author_id": author_id(item)}
    sale_ref = f"libsale:{item['id']}:{buyer['id']}"
    source = None
    for s in many("""SELECT s.id FROM school_members m JOIN schools s ON s.id=m.school_id WHERE m.user_id=? AND m.status='active'
                     AND s.status='certified' AND s.library_pays=1""", buyer["id"]):
        if ledger.balance(ledger.school(s["id"])) >= item["price_cents"]:     # the school has chosen to pay for its members' reading
            source = ledger.school(s["id"]); break
    fee, author, holder = ledger.library_sale(buyer["id"], row, f"Library: {item['title']}", sale_ref, source)
    sid = run("""INSERT INTO library_sales(item_id,buyer_id,price_cents,fee_cents,author_id,author_cents,holder_id,holder_cents,created_at)
                 VALUES (?,?,?,?,?,?,?,?,?)""", item["id"], buyer["id"], item["price_cents"], fee, row["author_id"], author,
             item["holder_id"], holder, now()).lastrowid
    run("INSERT INTO library_access(item_id,user_id,sale_id,created_at) VALUES (?,?,?,?)", item["id"], buyer["id"], sid, now())
    return sid
