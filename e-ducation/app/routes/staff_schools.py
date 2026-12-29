"""Certification of schools and their payouts."""
from ..core.compat import Blueprint, current_app, g, jsonify

from ..db import many, one, run, tx
from ..errors import require
from ..services import inform, ledger
from ..staffsec import audit, staff_required
from ..validate import body, integer, now, text

bp = Blueprint("staff_schools", __name__)
DESK = ("support", "management")


@bp.get("/staff/schools")
@staff_required(*DESK, write=False)
def overview():
    return jsonify(
        schools=many("""SELECT s.*, u.name AS applicant, u.email AS applicant_email,
            (SELECT COUNT(*) FROM school_members m WHERE m.school_id=s.id AND m.status='active') AS people,
            (SELECT COUNT(*) FROM school_members m WHERE m.school_id=s.id AND m.status='active' AND m.role='student') AS students,
            (SELECT COALESCE(SUM(amount),0) FROM ledger_entries WHERE account='school:'||s.id AND unit='CR') AS balance
            FROM schools s JOIN users u ON u.id=s.created_by ORDER BY CASE s.status WHEN 'pending' THEN 0 ELSE 1 END, s.id DESC"""),
        payouts=many("""SELECT p.*, s.name FROM school_payouts p JOIN schools s ON s.id=p.school_id WHERE p.status='pending' ORDER BY p.id"""))


@bp.post("/staff/schools/<int:sid>")
@staff_required(*DESK)
def decide(sid):
    """Certify only after checking the registration against the authority named. Suspending pauses everything."""
    data = body()
    status = {"certify": "certified", "reject": "rejected", "suspend": "suspended"}.get(data.get("decision"))
    require(status, "Choose certify, reject or suspend.")
    note = text(data, "note", "Note", lo=0 if status == "certified" else 5, hi=500)
    s = one("SELECT * FROM schools WHERE id=?", sid)
    require(s, "School not found.", 404)
    run("UPDATE schools SET status=?, decided_by=?, decided_at=?, decision_note=? WHERE id=?", status, g.staff["id"], now(), note, sid)
    if status == "certified" and not s["paid_until"]:       # the free trial starts at certification, sized for the students the school expects
        from ..services import schools as S
        t = S.tier_for(s["predicted_students"]) or S.tiers()[-1]
        run("UPDATE schools SET paid_until=?, plan_tier=?, plan_max=? WHERE id=?", now() + current_app.config["SCHOOL_TRIAL_DAYS"] * 86400, t["id"], t["max"], sid)
    inform.tell(s["created_by"], "school", {"school": s["name"], "what": f"Your school is now {status}"}, "#/schools")
    audit("school_" + status, f"school {sid}", note)
    return jsonify(ok=True)


@bp.post("/staff/schools/<int:sid>/plan")
@staff_required("management")
def comp_plan(sid):
    """Management may extend a school's plan without payment (a grant or an agreement). The reason is recorded."""
    data = body()
    days = integer(data, "days", "Days", 1, 3650)
    note = text(data, "note", "Reason", lo=5, hi=300)
    s = one("SELECT * FROM schools WHERE id=? AND status='certified'", sid)
    require(s, "School not found.", 404)
    run("UPDATE schools SET paid_until=? WHERE id=?", max(s["paid_until"], now()) + days * 86400, sid)
    audit("school_plan_extended", f"school {sid}", f"{days} days: {note}")
    return jsonify(ok=True)


@bp.post("/staff/schools/payouts/<int:pid>")
@staff_required("management")
def payout(pid):
    data = body()
    require(data.get("decision") in ("paid", "rejected"), "Choose paid or rejected.")
    paid = data["decision"] == "paid"
    with tx():
        p = one("SELECT * FROM school_payouts WHERE id=? AND status='pending'", pid)
        require(p, "This payout is closed.", 409)
        ledger.move("school_payout", "School paid" if paid else "School payout returned", ledger.school_payout(p["school_id"]),
                    ledger.EXTERNAL if paid else ledger.school(p["school_id"]), p["credits_cents"], f"schoolpay:{pid}")
        run("UPDATE school_payouts SET status=?, note=?, paid_at=? WHERE id=?", data["decision"], text(data, "note", "Note", lo=0, hi=300), now() if paid else None, pid)
    audit("school_payout_" + data["decision"], f"school payout {pid}", f"{p['mzn_cents'] / 100:.2f} MZN")
    return jsonify(ok=True)


@bp.post("/staff/certificates/<code>/revoke")
@staff_required(*DESK)
def revoke_certificate(code):
    """Withdraw a certificate that was issued in error. The public page then shows it as revoked."""
    note = text(body(), "note", "Reason", lo=5, hi=300)
    require(one("SELECT 1 FROM certificates WHERE code=?", code[:40]), "No certificate has this code.", 404)
    run("UPDATE certificates SET revoked=1 WHERE code=?", code[:40])
    audit("certificate_revoked", code[:40], note)
    return jsonify(ok=True)
