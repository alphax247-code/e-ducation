"""Management: indicators, money desk (payments, payouts, refunds), staff accounts, audit."""
from ..core.compat import Blueprint, current_app, g, jsonify, request
from ..core.compat import generate_password_hash

from .. import gateway
from ..db import many, one, run, tx
from ..errors import require
from ..services import kpi, ledger, payments, payouts
from ..staffsec import DEPARTMENTS, audit, staff_required
from ..validate import body, integer, now, text

bp = Blueprint("staff_manage", __name__)
MANAGE = ("management",)


@bp.get("/staff/kpi")
@staff_required("management", write=False)
def indicators():
    days = int(request.args.get("days", 30))
    require(days in (7, 30, 90), "Choose 7, 30 or 90 days.")
    return jsonify(scorecard=kpi.scorecard(days), series=kpi.series(min(days, 30)))


@bp.get("/staff/finance")
@staff_required("management", write=False)
def finance():
    return jsonify(
        method={"payouts": gateway.provider().payouts},
        payments=many("""SELECT p.*, u.name, u.email FROM payments p JOIN users u ON u.id=p.user_id
                         WHERE p.status IN ('pending','review') ORDER BY p.id"""),
        payouts=many("""SELECT p.*, u.name, u.email FROM payouts p JOIN users u ON u.id=p.user_id
                        WHERE p.status IN ('pending','processing') ORDER BY p.id"""),
        refunds=many("""SELECT r.*, u.name, l.title, s.name AS requested_by_name FROM refunds r JOIN users u ON u.id=r.user_id
                        JOIN lessons l ON l.id=r.lesson_id JOIN staff s ON s.id=r.requested_by
                        WHERE r.status='pending' ORDER BY r.id"""))


def _decision():
    value = body().get("decision")
    require(value in ("approve", "reject"), "Choose approve or reject.")
    return value == "approve"


@bp.post("/staff/finance/payments/<int:payment_id>")
@staff_required(*MANAGE)
def decide_payment(payment_id):
    if _decision():
        # a payment held for review (amount mismatch) is released by a person, then confirmed like any other
        run("UPDATE payments SET status='pending' WHERE id=? AND status='review'", payment_id)
        payments.confirm(payment_id)
    else:
        require(run("UPDATE payments SET status='rejected' WHERE id=? AND status IN ('pending','review')", payment_id).rowcount,
                "This payment is not waiting for confirmation.", 409)
    audit("payment_" + ("approved" if body()["decision"] == "approve" else "rejected"), f"payment {payment_id}")
    return jsonify(ok=True)


@bp.post("/staff/finance/payouts/<int:payout_id>")
@staff_required(*MANAGE)
def decide_payout(payout_id):
    approve = _decision()
    p = one("SELECT * FROM payouts WHERE id=? AND status IN ('pending','processing')", payout_id)
    require(p, "This payout is not open.", 409)
    if approve and p["status"] == "pending" and gateway.provider().payouts:
        payouts.dispatch(payout_id)          # the gateway sends it; the result arrives by reply or webhook
        audit("payout_sent", f"payout {payout_id}", f"{p['mzn_cents'] / 100:.2f} MZN")
        return jsonify(ok=True, sent=True)
    # by hand: staff paid it outside (or confirmed that a 'processing' one went through), or declined it
    payouts.finish(payout_id, approve)
    audit("payout_" + ("paid" if approve else "declined"), f"payout {payout_id}", f"{p['mzn_cents'] / 100:.2f} MZN")
    return jsonify(ok=True)


@bp.post("/staff/finance/refunds/<int:refund_id>")
@staff_required(*MANAGE)
def decide_refund(refund_id):
    approve = _decision()
    note = text(body(), "note", "Note", lo=0, hi=500)
    with tx():
        r = one("SELECT * FROM refunds WHERE id=? AND status='pending'", refund_id)
        require(r, "This refund is not pending.", 409)
        if approve:
            lesson = one("SELECT * FROM lessons WHERE id=?", r["lesson_id"])
            teacher, fee = ledger.split(r["amount_cents"])
            ledger.post("refund", f"Refund: {lesson['title']}", [
                (ledger.earnings(lesson["teacher_id"]), "CR", -teacher), (ledger.REVENUE_FEES, "CR", -fee),
                (ledger.wallet(r["user_id"]), "CR", r["amount_cents"])], f"refund:{refund_id}")
        run("UPDATE refunds SET status=?, decided_by=?, decided_at=?, note=? WHERE id=?",
            "approved" if approve else "rejected", g.staff["id"], now(), note, refund_id)
    audit("refund_" + ("approved" if approve else "rejected"), f"refund {refund_id}", f"{r['amount_cents'] / 100:.2f} credits")
    return jsonify(ok=True)


@bp.get("/staff/people")
@staff_required("management", "tech", write=False)
def people():
    return jsonify(many("""SELECT id, email, name, department, active, totp_on, created_at FROM staff ORDER BY department, name"""))


@bp.post("/staff/people")
@staff_required("management")
def create_person():
    data = body()
    dept = data.get("department")
    require(dept in DEPARTMENTS, "Choose a department.")
    require(dept != "board" or g.staff["department"] == "board", "Only the Board can add Board members.", 403)
    email = text(data, "email", lo=5, hi=200).lower()
    require("@" in email, "Enter a valid email address.")
    require(not one("SELECT 1 FROM staff WHERE email=?", email), "That email already has a staff account.", 409)
    sid = run("INSERT INTO staff(email,name,department,password_hash,created_by,created_at) VALUES (?,?,?,?,?,?)",
              email, text(data, "name", lo=2, hi=80), dept, generate_password_hash(text(data, "password", "Temporary password", lo=10, hi=128)),
              g.staff["id"], now()).lastrowid
    audit("staff_created", f"staff {sid}", f"{email} in {dept}")
    return jsonify(id=sid), 201


@bp.post("/staff/people/<int:staff_id>/active")
@staff_required("management")
def set_active(staff_id):
    target = one("SELECT * FROM staff WHERE id=?", staff_id)
    require(target, "Staff member not found.", 404)
    require(target["id"] != g.staff["id"], "You cannot deactivate yourself.")
    require(target["department"] != "board" or g.staff["department"] == "board", "Only the Board can change Board members.", 403)
    on = 1 if body().get("active") else 0
    run("UPDATE staff SET active=? WHERE id=?", on, staff_id)
    if not on:
        run("DELETE FROM staff_sessions WHERE staff_id=?", staff_id)
    audit("staff_activated" if on else "staff_deactivated", f"staff {staff_id}", target["email"])
    return jsonify(ok=True)


@bp.post("/staff/people/<int:staff_id>/reset-2fa")
@staff_required("management")
def reset_2fa(staff_id):
    target = one("SELECT * FROM staff WHERE id=?", staff_id)
    require(target and (target["department"] != "board" or g.staff["department"] == "board"), "Not allowed.", 403)
    run("UPDATE staff SET totp_on=0, totp_secret=NULL WHERE id=?", staff_id)
    run("DELETE FROM staff_sessions WHERE staff_id=?", staff_id)
    audit("2fa_reset", f"staff {staff_id}", target["email"])
    return jsonify(ok=True)


@bp.get("/staff/audit")
@staff_required("management", write=False)
def audit_trail():
    return jsonify(many("SELECT * FROM audit_log ORDER BY id DESC LIMIT 200"))
