"""Money going out. Withdrawals lock credits in payout:<user> first, so they cannot be spent twice.
Then either a staff member pays by hand, or the gateway pays automatically. Failures return the credits."""
from ..core.compat import current_app

from .. import gateway
from ..db import many, one, run, tx
from ..errors import ApiError, require
from ..validate import now
from . import ledger


def request(user, amount, destination, own_phone):
    cfg = current_app.config
    require(amount >= cfg["MIN_PAYOUT_CENTS"], f"The smallest withdrawal is {cfg['MIN_PAYOUT_CENTS'] / 100:g} credits.")
    available, waiting = ledger.withdrawable(user["id"])
    require(amount <= available, "That is more than you can withdraw now. Recent earnings can be withdrawn after the waiting period."
            if waiting else "That is more than your earnings.", 402)
    review = 0 if own_phone else 1    # sending money to a number that is not the account's own phone gets a human look
    with tx():
        ledger.move("payout_request", "Payout requested", ledger.earnings(user["id"]), ledger.payout(user["id"]), amount)
        pid = run("""INSERT INTO payouts(user_id,credits_cents,mzn_cents,destination,created_at,provider,needs_review)
                     VALUES (?,?,?,?,?,?,?)""", user["id"], amount, ledger.credits_to_mzn(amount), destination, now(),
                  gateway.provider().name, review).lastrowid
    auto = cfg["PAYOUT_AUTO_MAX_CENTS"]
    if gateway.provider().payouts and not review and auto and amount <= auto:
        dispatch(pid)
    return pid


def finish(payout_id, paid, failure=""):
    """Settle the locked credits: paid -> leave the system; failed/declined -> back to earnings."""
    with tx():
        p = one("SELECT * FROM payouts WHERE id=? AND status IN ('pending','processing')", payout_id)
        require(p, "This payout is not open.", 409)
        ledger.move("payout", "Payout sent" if paid else "Payout returned", ledger.payout(p["user_id"]),
                    ledger.EXTERNAL if paid else ledger.earnings(p["user_id"]), p["credits_cents"], f"payout:{payout_id}")
        run("UPDATE payouts SET status=?, failure=?, paid_at=? WHERE id=?", "paid" if paid else "failed" if failure else "rejected",
            failure[:200], now() if paid else None, payout_id)
    return p


def dispatch(payout_id):
    """Send one pending payout through the gateway. Safe to call again: only 'pending' payouts are sent."""
    with tx():
        p = one("SELECT * FROM payouts WHERE id=? AND status='pending'", payout_id)
        require(p, "This payout is not waiting to be sent.", 409)
        run("UPDATE payouts SET status='processing' WHERE id=?", payout_id)   # claim it before the network call
    prov = gateway.provider()
    require(prov.payouts, "Automatic payouts are not switched on.", 409)
    try:
        out = prov.send_payout(p, p["destination"])
    except gateway.ProviderError as exc:
        # We cannot tell whether the provider acted. Leave it 'processing' for a person to check, never resend blindly.
        current_app.logger.error("payout %s: %s", payout_id, exc)
        run("UPDATE payouts SET failure=? WHERE id=?", str(exc)[:200], payout_id)
        raise ApiError("The payment service did not confirm the payout. It is marked for checking and nothing was lost.", 502)
    run("UPDATE payouts SET external_id=? WHERE id=?", out["external_id"], payout_id)
    if out["status"] == "paid":
        finish(payout_id, True)
    elif out["status"] == "failed":
        finish(payout_id, False, "Declined by the provider")


def on_provider_result(reference, ok, reason):
    if not reference.startswith("PAYOUT-"):
        return "unknown_reference"
    pid = int(reference.split("-", 1)[1]) if reference.split("-", 1)[1].isdigit() else 0
    if not one("SELECT 1 FROM payouts WHERE id=? AND status IN ('pending','processing')", pid):
        return "already_settled"
    finish(pid, ok, "" if ok else (reason or "Declined by the provider"))
    return "paid" if ok else "returned"


def reconcile():
    for p in many("SELECT * FROM payouts WHERE status='processing' AND external_id IS NOT NULL AND provider!='manual' LIMIT 50"):
        try:
            state = gateway.by_name(p["provider"]).check_payout(p)
        except gateway.ProviderError:
            continue
        if state == "paid":
            finish(p["id"], True)
        elif state == "failed":
            finish(p["id"], False, "Declined by the provider")
