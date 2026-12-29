"""Money coming in. A payment is created, handed to a provider, and confirmed exactly once:
by the provider's webhook, by the reconciliation job, or by a staff member (manual mode).
Subscriptions are 100% revenue; credit purchases fill the wallet."""
import json
import secrets

from ..core.compat import current_app

from .. import gateway
from ..db import many, one, run, tx
from ..errors import ApiError, require
from ..validate import now
from . import ledger

OPEN = ("pending",)


def extend_subscription(user_id):
    row = one("SELECT teacher_until FROM users WHERE id=?", user_id)
    until = max(row["teacher_until"], now()) + current_app.config["SUBSCRIPTION_DAYS"] * 86400
    run("UPDATE users SET teacher_until=? WHERE id=?", until, user_id)
    run("INSERT INTO subscription_log(user_id,starts_at,ends_at,created_at) VALUES (?,?,?,?)",
        user_id, max(row["teacher_until"], now()), until, now())


def _extend_school(p):
    """Paid months are added after whatever is left; the tier and its student cap are those the payment was priced for."""
    from . import schools
    s = one("SELECT paid_until FROM schools WHERE id=?", p["school_id"])
    tier = next(t for t in schools.tiers() if t["id"] == p["tier"])
    until = max(s["paid_until"], now()) + p["months"] * current_app.config["SUBSCRIPTION_DAYS"] * 86400
    run("UPDATE schools SET paid_until=?, plan_tier=?, plan_max=? WHERE id=?", until, tier["id"], tier["max"], p["school_id"])


def confirm(payment_id):
    """Idempotent in effect: a second call raises 409 and changes nothing."""
    with tx():
        p = one("SELECT * FROM payments WHERE id=?", payment_id)
        require(p and p["status"] == "pending", "This payment is not waiting for confirmation.", 409)
        ref, mzn = f"payment:{payment_id}", p["mzn_cents"]
        if p["school_id"]:
            ledger.post("school_plan", "School plan", [(ledger.EXTERNAL, "MZN", -mzn), (ledger.REVENUE_SUBS, "MZN", mzn)], ref)
            _extend_school(p)
        elif p["purpose"] == "subscription":
            ledger.post("subscription", "Teacher subscription",
                        [(ledger.EXTERNAL, "MZN", -mzn), (ledger.REVENUE_SUBS, "MZN", mzn)], ref)
            extend_subscription(p["user_id"])
        else:
            ledger.post("credit_purchase", "Credits bought", [
                (ledger.EXTERNAL, "MZN", -mzn), ("clearing:credit_sales", "MZN", mzn),
                (ledger.EXTERNAL, "CR", -p["credits_cents"]),
                (ledger.wallet(p["user_id"]), "CR", p["credits_cents"])], ref)
        run("UPDATE payments SET status='confirmed', confirmed_at=?, updated_at=? WHERE id=?", now(), now(), payment_id)


def _close(payment_id, status, reason):
    return run("UPDATE payments SET status=?, failure=?, updated_at=? WHERE id=? AND status='pending'",
               status, reason[:200], now(), payment_id).rowcount


def start(user, purpose, credits, mzn, msisdn=None, typed_reference=None, school=None):
    """Create the payment and ask the provider to collect it. Returns the stored row."""
    prov = gateway.provider()
    reference = typed_reference if prov.name == "manual" else f"EDU-{user['id']}-{secrets.token_hex(6).upper()}"
    if prov.pushes and prov.name != "sandbox":
        require(msisdn, "A phone number is needed to send the payment request.")
        # a customer cannot have a pile of unfinished requests
        require(one("SELECT COUNT(*) n FROM payments WHERE user_id=? AND status='pending' AND provider!='manual'", user["id"])["n"] < 3,
                "You have payment requests still waiting. Approve or wait for them to expire, then try again.", 429)
    with tx():
        require(not one("SELECT 1 FROM payments WHERE reference=?", reference), "That transaction ID has already been submitted.", 409)
        pid = run("""INSERT INTO payments(user_id,purpose,credits_cents,mzn_cents,reference,created_at,provider,msisdn,updated_at,school_id,tier,months)
                     VALUES (?,?,?,?,?,?,?,?,?,?,?,?)""", user["id"], purpose, credits, mzn, reference, now(), prov.name, msisdn, now(),
                  school and school["id"], school and school["tier"], school["months"] if school else 0).lastrowid
    payment = one("SELECT * FROM payments WHERE id=?", pid)
    try:
        out = prov.start_charge(payment, msisdn)
    except gateway.ProviderError as exc:
        _close(pid, "failed", str(exc))
        current_app.logger.warning("charge could not start: %s", exc)
        raise ApiError("The payment service is not answering. Nothing was charged. Please try again in a few minutes.", 502)
    run("UPDATE payments SET external_id=? WHERE id=?", out["external_id"], pid)
    if out["status"] == "confirmed":
        confirm(pid)
    elif out["status"] == "failed":
        _close(pid, "failed", out.get("note", "Declined"))
    return one("SELECT * FROM payments WHERE id=?", pid)


def handle_event(event):
    """A verified webhook event. Returns an outcome string for the log. Repeats and unknown references change nothing."""
    from . import payouts
    if event.kind.startswith("charge."):
        p = one("SELECT * FROM payments WHERE reference=?", event.reference)
        if not p:
            return "unknown_reference"
        if event.kind == "charge.succeeded":
            if event.amount_mzn_cents and event.amount_mzn_cents != p["mzn_cents"]:
                run("UPDATE payments SET status='review', failure=?, updated_at=? WHERE id=? AND status='pending'",
                    f"Provider reported {event.amount_mzn_cents / 100:.2f} MZN, expected {p['mzn_cents'] / 100:.2f}", now(), p["id"])
                current_app.logger.error("payment %s amount mismatch", p["id"])
                return "amount_mismatch"
            if p["status"] == "pending":
                confirm(p["id"])
                return "confirmed"
            return "already_" + p["status"]
        _close(p["id"], "failed", event.reason or "Declined")
        return "failed"
    if event.kind.startswith("payout."):
        return payouts.on_provider_result(event.reference, event.kind == "payout.succeeded", event.reason)
    return "ignored"


def record_webhook(provider_name, event, raw_kind):
    """Remember each event id. Returns False if we have seen it already."""
    try:
        run("INSERT INTO webhook_events(provider,event_id,kind,payload,received_at) VALUES (?,?,?,?,?)",
            provider_name, event.id, raw_kind, json.dumps(event.__dict__), now())
        return True
    except Exception:
        return False


def reconcile():
    """Run from the job loop: ask the provider about charges that are still open, and expire stale ones."""
    cfg = current_app.config
    for p in many("SELECT * FROM payments WHERE status='pending' AND provider!='manual' AND created_at<? LIMIT 50", now() - 90):
        try:
            state = gateway.by_name(p["provider"]).check_charge(p)
        except gateway.ProviderError as exc:
            current_app.logger.warning("reconcile payment %s: %s", p["id"], exc)
            state = "pending"
        if state == "confirmed":
            try:
                confirm(p["id"])
            except ApiError:
                pass
        elif state == "failed":
            _close(p["id"], "failed", "Declined by the provider")
        elif p["created_at"] < now() - cfg["PAYMENT_EXPIRY_MINUTES"] * 60:
            _close(p["id"], "expired", "Not approved in time")
