import hashlib
import hmac
import json
import time

import pytest

from app import create_app, gateway
from app.db import many, one
from app.gateway.http import HttpGateway
from app.services import ledger
from conftest import H, Staff, User

PDF = b"%PDF-1.4 "


def db(app, sql, *args):
    import sqlite3
    conn = sqlite3.connect(app.config["DATA_DIR"] + "/education.db")
    conn.execute(sql, args); conn.commit(); conn.close()


def give(app, uid, cents, aged=True):
    """Put earnings on an account (as if teaching income), by default old enough to withdraw."""
    with app.app_context():
        ledger.move("test", "seed", ledger.EXTERNAL, ledger.earnings(uid), cents)
    if aged:
        db(app, "UPDATE ledger_tx SET created_at=created_at-?", 10 * 86400)


def bal(app, acct):
    with app.app_context():
        return ledger.balance(acct)


@pytest.fixture
def gw(tmp_path, monkeypatch):
    """App wired to a fake payment gateway; nothing touches the network."""
    calls = []

    def fake(self, method, path, payload=None):
        calls.append((method, path, payload))
        if method == "POST" and path == "/charges":
            return {"id": "ch_1", "status": "pending"}
        if method == "POST" and path == "/payouts":
            return {"id": "po_1", "status": "pending"}
        return {"status": "pending"}
    monkeypatch.setattr(HttpGateway, "_call", fake)
    from app import notify, security
    notify.SENT.clear(); security._failures.clear()
    app = create_app({"DATA_DIR": str(tmp_path), "PAYMENTS_MODE": "gateway", "GATEWAY_URL": "http://gw.invalid", "GATEWAY_KEY": "k",
                      "GATEWAY_WEBHOOK_SECRET": "s3cret", "RUN_JOBS": False, "TESTING": True, "STAFF_2FA": False, "NOTIFY_CAPTURE": True})
    app.calls = calls
    return app


@pytest.fixture
def gmake(gw):
    return lambda email, name="Person": User(gw, email, name)


@pytest.fixture
def gstaff(gw):
    return lambda dept, email=None: Staff(gw, email or f"{dept}@x.test", dept.title(), dept)


def hook(app, events):
    raw = json.dumps({"events": events}).encode()
    sig = hmac.new(b"s3cret", raw, hashlib.sha256).hexdigest()
    return app.test_client().post("/api/webhooks/gateway", data=raw, headers={"X-Signature": sig, "Content-Type": "application/json"})


def test_charge_pending_then_webhook_confirms_once(gw, gmake):
    u = gmake("u@x.test")
    r = u.post("/payments", {"purpose": "credits", "credits": 10, "msisdn": "+258841234567"})
    assert r.status_code == 201 and r.json["status"] == "pending"
    assert u.me()["wallet"] == 0
    ref = one_ref(gw)
    ev = {"event_id": "e1", "type": "charge.succeeded", "reference": ref["reference"], "amount_mzn_cents": ref["mzn_cents"]}
    assert hook(gw, [ev]).status_code == 200
    assert u.me()["wallet"] == 1000
    assert hook(gw, [ev]).status_code == 200          # same event again: nothing happens twice
    assert hook(gw, [{**ev, "event_id": "e2"}]).status_code == 200   # a different event for a settled payment too
    assert u.me()["wallet"] == 1000


def one_ref(app):
    import sqlite3
    c = sqlite3.connect(app.config["DATA_DIR"] + "/education.db"); c.row_factory = sqlite3.Row
    r = dict(c.execute("SELECT * FROM payments ORDER BY id DESC").fetchone()); c.close()
    return r


def test_webhook_rejects_bad_signature_and_amount_mismatch(gw, gmake):
    u = gmake("u@x.test")
    u.post("/payments", {"purpose": "credits", "credits": 10, "msisdn": "+258841234567"})
    p = one_ref(gw)
    bad = gw.test_client().post("/api/webhooks/gateway", data=b"{}", headers={"X-Signature": "00", "Content-Type": "application/json"})
    assert bad.status_code in (400, 401, 403)
    hook(gw, [{"event_id": "e9", "type": "charge.succeeded", "reference": p["reference"], "amount_mzn_cents": p["mzn_cents"] - 1}])
    assert u.me()["wallet"] == 0
    assert one_ref(gw)["status"] == "review"


def test_failed_charge_and_expiry(gw, gmake):
    u = gmake("u@x.test")
    u.post("/payments", {"purpose": "credits", "credits": 10, "msisdn": "+258841234567"})
    p = one_ref(gw)
    hook(gw, [{"event_id": "f1", "type": "charge.failed", "reference": p["reference"], "reason": "Insufficient funds"}])
    assert one_ref(gw)["status"] == "failed"
    u.post("/payments", {"purpose": "credits", "credits": 10, "msisdn": "+258841234567"})
    db(gw, "UPDATE payments SET created_at=created_at-86400, updated_at=updated_at-86400 WHERE status='pending'")
    with gw.app_context():
        from app.services import payments
        payments.reconcile()
    assert one_ref(gw)["status"] == "expired"


def test_payout_hold_minimum_and_return(app, make):
    t = make("t@x.test")
    give(app, t.id, 5000, aged=False)
    assert t.post("/payouts", {"credits": 40, "destination": "+258841111111"}).status_code == 402   # still inside the hold
    db(app, "UPDATE ledger_tx SET created_at=created_at-?", 10 * 86400)
    assert t.post("/payouts", {"credits": 0.5, "destination": "+258841111111"}).status_code == 400
    r = t.post("/payouts", {"credits": 40, "destination": "+258841111111"})
    assert r.status_code == 201, r.json
    assert bal(app, ledger.earnings(t.id)) == 1000 and bal(app, ledger.payout(t.id)) == 4000
    assert t.post("/payouts", {"credits": 20, "destination": "+258841111111"}).status_code == 402   # cannot spend it twice


def test_payout_to_other_number_needs_review_and_staff_decides(app, make, staff):
    t, m = make("t@x.test"), staff("management")
    give(app, t.id, 5000)
    pid = t.post("/payouts", {"credits": 30, "destination": "+258849999999"}).json["id"]
    assert one_row(app, "SELECT needs_review FROM payouts WHERE id=?", pid)["needs_review"] == 1
    assert m.post(f"/staff/finance/payouts/{pid}", {"decision": "reject"}).status_code == 200
    assert bal(app, ledger.earnings(t.id)) == 5000       # credits returned
    assert m.post(f"/staff/finance/payouts/{pid}", {"decision": "approve"}).status_code == 409


def one_row(app, sql, *a):
    import sqlite3
    c = sqlite3.connect(app.config["DATA_DIR"] + "/education.db"); c.row_factory = sqlite3.Row
    r = c.execute(sql, a).fetchone(); c.close()
    return dict(r) if r else None


def test_gateway_payout_sent_by_staff_and_failure_returns_credits(gw, gmake, gstaff):
    t, m = gmake("t@x.test"), gstaff("management")
    give(gw, t.id, 5000)
    gw.config["GATEWAY_PAYOUTS"] = 1
    me = t.me()
    pid = t.post("/payouts", {"credits": 30, "destination": t.phone}).json["id"]
    assert m.post(f"/staff/finance/payouts/{pid}", {"decision": "approve"}).status_code == 200
    assert ("POST", "/payouts") in [(c[0], c[1]) for c in gw.calls]
    assert one_row(gw, "SELECT status FROM payouts WHERE id=?", pid)["status"] == "processing"
    hook(gw, [{"event_id": "p1", "type": "payout.failed", "reference": f"PAYOUT-{pid}", "reason": "Wrong number"}])
    assert one_row(gw, "SELECT status FROM payouts WHERE id=?", pid)["status"] == "failed"
    assert bal(gw, ledger.earnings(t.id)) == 5000


# ---- library ----

def own_work(u, title="My notes", content=b"1"):
    r = u.upload("/library", {"collection": "original", "title": title, "year": 2026, "category": "Sciences", "subject": "Physics",
                              "declare": "yes"}, title + ".pdf", PDF + content)
    assert r.status_code in (200, 201), r.json
    return r.json["id"]


def third_party(u, title="Froid book", content=b"2"):
    r = u.upload("/library", {"collection": "publication", "title": title, "author": "Sigmund Froid", "year": 1900, "category": "Sciences",
                              "subject": "Psychology", "rights": "public_domain", "declare": "yes"}, title + ".pdf", PDF + content)
    assert r.status_code in (200, 201), r.json
    return r.json["id"]


def test_third_party_work_is_free_and_cannot_be_priced(app, make):
    u = make("u@x.test")
    i = third_party(u)
    assert u.post(f"/library/{i}/price", {"price": 5}).status_code == 403
    assert one_row(app, "SELECT rights_class,price_cents FROM library_items WHERE id=?", i) == {"rights_class": "third_party", "price_cents": 0}
    other = make("o@x.test")
    assert other.get(f"/library/{i}/download").status_code == 200
    assert other.post(f"/library/{i}/buy").status_code == 409


def test_original_price_review_buy_split_and_download_gate(app, make, staff):
    a, b = make("a@x.test"), make("b@x.test")
    s = staff("support")
    i = own_work(a)
    assert a.post(f"/library/{i}/price", {"price": 10}).status_code == 202
    assert b.get(f"/library/{i}/download").status_code == 200      # not for sale until approved
    [rv] = s.get("/staff/rights").json["reviews"]
    assert s.post(f"/staff/rights/{rv['id']}", {"decision": "approve"}).status_code == 200
    b.buy(20)
    assert b.get(f"/library/{i}/download").status_code == 402
    assert b.post(f"/library/{i}/buy").status_code == 200
    assert b.get(f"/library/{i}/download").status_code == 200
    assert b.post(f"/library/{i}/buy").status_code == 409
    assert b.me()["wallet"] == 1000
    assert bal(app, ledger.earnings(a.id)) == 900
    assert bal(app, ledger.REVENUE_LIBRARY) == 100
    assert make("c@x.test").get(f"/library/{i}/download").status_code == 402
    assert a.get(f"/library/{i}/download").status_code == 200       # the author keeps their own work


def test_poor_buyer_cannot_buy(app, make, staff):
    a, b, s = make("a@x.test"), make("b@x.test"), staff("support")
    i = own_work(a)
    a.post(f"/library/{i}/price", {"price": 10})
    s.post(f"/staff/rights/{s.get('/staff/rights').json['reviews'][0]['id']}", {"decision": "approve"})
    assert b.post(f"/library/{i}/buy").status_code == 402
    assert bal(app, ledger.earnings(a.id)) == 0


def test_trusted_author_skips_review(app, make, staff):
    a, s = make("a@x.test"), staff("support")
    for n in range(3):
        i = own_work(a, f"Work{n}", str(n).encode())
        a.post(f"/library/{i}/price", {"price": 5})
        s.post(f"/staff/rights/{s.get('/staff/rights').json['reviews'][0]['id']}", {"decision": "approve"})
    i = own_work(a, "Work9", b"9")
    assert a.post(f"/library/{i}/price", {"price": 5}).json["status"] == "on_sale"


def test_price_limits(app, make):
    a = make("a@x.test")
    i = own_work(a)
    assert a.post(f"/library/{i}/price", {"price": 0.5}).status_code == 400
    assert a.post(f"/library/{i}/price", {"price": 100000}).status_code == 400


def test_verified_translation_earns_with_holder_share(app, make, staff):
    t, b, s = make("t@x.test"), make("b@x.test"), staff("support")
    i = third_party(t, "Traducao")
    hid = s.post("/staff/rights/holders", {"name": "Publisher Lda", "kind": "publisher", "agreement": "AG-1", "destination": "+258842222222"}).json["id"]
    assert t.post(f"/library/{i}/translation", {"source_work": "Traumdeutung, Freud, 1899", "source_language": "German",
                                                  "evidence": "Aligned with the original, page references in the notes"}).status_code == 400  # needs the declaration
    assert t.post(f"/library/{i}/translation", {"declare": "yes", "source_work": "Traumdeutung, Freud, 1899", "source_language": "German",
                                                  "evidence": "Aligned with the original, page references in the notes"}).status_code == 201
    [rv] = s.get("/staff/rights").json["reviews"]
    assert s.post(f"/staff/rights/{rv['id']}", {"decision": "approve", "holder_id": hid}).status_code == 200
    assert t.post(f"/library/{i}/price", {"price": 10}).status_code == 202
    s.post(f"/staff/rights/{s.get('/staff/rights').json['reviews'][0]['id']}", {"decision": "approve"})
    b.buy(20)
    assert b.post(f"/library/{i}/buy").status_code == 200
    # 10.00: fee 1.00, net 9.00, holder 50% = 4.50, translator 4.50
    assert bal(app, ledger.holder(hid)) == 450 and bal(app, ledger.earnings(t.id)) == 450


def test_rights_bound_pays_holder_not_uploader_and_clawback(app, make, staff):
    u, b, s, m = make("u@x.test"), make("b@x.test"), staff("support"), staff("management")
    i = own_work(u)
    u.post(f"/library/{i}/price", {"price": 10})
    s.post(f"/staff/rights/{s.get('/staff/rights').json['reviews'][0]['id']}", {"decision": "approve"})
    b.buy(20)
    b.post(f"/library/{i}/buy")
    assert bal(app, ledger.earnings(u.id)) == 900
    hid = s.post("/staff/rights/holders", {"name": "Estate", "kind": "estate", "agreement": "AG-2", "destination": "+258843333333"}).json["id"]
    r = s.post(f"/staff/library/{i}/classify", {"rights_class": "rights_bound", "holder_id": hid, "price": 10, "note": "Complaint upheld", "claw_back": True})
    assert r.status_code == 200 and r.json["moved_cents"] == 900
    assert bal(app, ledger.earnings(u.id)) == 0 and bal(app, ledger.holder(hid)) == 900
    c = make("c@x.test"); c.buy(20)
    assert c.post(f"/library/{i}/buy").status_code == 200
    assert bal(app, ledger.earnings(u.id)) == 0            # uploader earns nothing from it now
    assert bal(app, ledger.holder(hid)) == 1800
    assert u.post(f"/library/{i}/price", {"price": 1}).status_code == 403
    # pay the holder out
    p = m.post(f"/staff/rights/holders/{hid}/payout", {"credits": 18})
    assert p.status_code == 201
    assert m.post(f"/staff/rights/holders/{hid}/payout", {"credits": 18}).status_code == 402
    assert m.post(f"/staff/rights/payouts/{p.json['id']}", {"decision": "paid"}).status_code == 200
    assert bal(app, ledger.holder(hid)) == 0


def test_dispute_pauses_sales(app, make, staff):
    a, b, s = make("a@x.test"), make("b@x.test"), staff("support")
    i = own_work(a)
    a.post(f"/library/{i}/price", {"price": 5})
    s.post(f"/staff/rights/{s.get('/staff/rights').json['reviews'][0]['id']}", {"decision": "approve"})
    b.buy(20)
    s.post(f"/staff/library/{i}/dispute", {"disputed": True})
    assert b.post(f"/library/{i}/buy").status_code == 409
    s.post(f"/staff/library/{i}/dispute", {"disputed": False})
    assert b.post(f"/library/{i}/buy").status_code == 200


def test_staff_rights_permissions(app, make, staff):
    assert staff("tech").get("/staff/rights").status_code == 403
    assert staff("board", "bd@x.test").get("/staff/rights").status_code == 200
    assert staff("board", "bd2@x.test").post("/staff/rights/holders", {"name": "X"}).status_code == 403
    assert make("u@x.test").get("/staff/rights").status_code == 401
