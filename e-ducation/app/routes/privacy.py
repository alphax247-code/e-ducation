"""Your data: download everything held about you, or close the account."""
import secrets

from ..core.compat import Blueprint, g, jsonify
from ..core.compat import check_password_hash, generate_password_hash

from .. import security
from ..db import many, one, run, tx
from ..errors import require
from ..security import login_required
from ..services import ledger
from ..validate import body, text

bp = Blueprint("privacy", __name__)

# table, column holding the user id, columns that are safe to hand back
EXPORT = [
    ("enrollments", "user_id", "course_id, created_at"),
    ("bookings", "user_id", "*"),
    ("attempts", "user_id", "*"),
    ("payments", "user_id", "id, purpose, credits_cents, mzn_cents, status, created_at"),
    ("payouts", "user_id", "*"),
    ("notifications", "user_id", "*"),
    ("forum_posts", "user_id", "*"),
    ("forum_threads", "user_id", "*"),
    ("certificates", "user_id", "code, course_id, final, issued_at, revoked"),
    ("school_members", "user_id", "school_id, role, status, class_id, created_at"),
    ("guardianships", "guardian_id", "school_id, student_member_id, relation, status"),
    ("library_access", "user_id", "*"),
]


@bp.get("/me/export")
@login_required
def export():
    """Everything we hold that is yours, as JSON. Other people's details are not included."""
    uid = g.user["id"]
    out = {"profile": one("SELECT id, email, phone, name, language, created_at, teacher_until FROM users WHERE id=?", uid),
           "balances": {"wallet": ledger.balance(ledger.wallet(uid)), "earnings": ledger.balance(ledger.earnings(uid)), "held": ledger.balance(ledger.held(uid))}}
    for table, col, cols in EXPORT:
        try:
            out[table] = many(f"SELECT {cols} FROM {table} WHERE {col}=?", uid)
        except Exception:        # a table this install does not have
            continue
    out["courses_taught"] = many("SELECT id, title, subject, created_at FROM courses WHERE teacher_id=?", uid)
    out["ledger"] = many("""SELECT t.kind, t.memo, t.created_at, e.account, e.unit, e.amount FROM ledger_entries e JOIN ledger_tx t ON t.id=e.tx_id
                            WHERE e.account IN (?,?,?) ORDER BY e.id""", ledger.wallet(uid), ledger.earnings(uid), ledger.held(uid))
    r = jsonify(out)
    r.headers["Content-Disposition"] = "attachment; filename=my-e-ducation-data.json"
    return r


@bp.post("/me/delete")
@login_required
def delete():
    """Close the account. Personal details are erased; lesson records, ledger lines and posts stay but no longer name you."""
    uid, data = g.user["id"], body()
    row = one("SELECT password_hash FROM users WHERE id=?", uid)
    require(check_password_hash(row["password_hash"], text(data, "password", lo=1, hi=128)), "Your password is not correct.", 403)
    require(data.get("confirm") == "delete my account", "Type: delete my account")
    for acct, why in ((ledger.wallet(uid), "credits in your wallet"), (ledger.earnings(uid), "earnings"), (ledger.held(uid), "held credits")):
        require(ledger.balance(acct) == 0, f"You still have {why}. Spend or withdraw them first.", 409)
    require(not one("SELECT 1 FROM payouts WHERE user_id=? AND status='pending'", uid), "A withdrawal is still pending.", 409)
    require(not one("SELECT 1 FROM school_members WHERE user_id=? AND role='board' AND status='active'", uid),
            "You sit on a school's Board. Hand that role over first.", 409)
    require(not one("SELECT 1 FROM lessons WHERE teacher_id=? AND status IN ('scheduled','live')", uid), "Cancel your upcoming lessons first.", 409)
    with tx():
        run("UPDATE users SET email=?, phone=NULL, name='Deleted user', password_hash=?, phone_verified=0, teacher_until=0 WHERE id=?",
            f"deleted-{uid}-{secrets.token_hex(4)}@deleted.invalid", generate_password_hash(secrets.token_hex(16)), uid)
        run("DELETE FROM sessions WHERE user_id=?", uid)
        run("DELETE FROM notifications WHERE user_id=?", uid)
        run("UPDATE school_members SET status='left' WHERE user_id=?", uid)
        run("UPDATE guardianships SET status='ended' WHERE guardian_id=?", uid)
    return security.end_session(jsonify(ok=True))
