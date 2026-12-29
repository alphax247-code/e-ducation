"""Credits, teacher subscription, earnings and payouts."""
from ..core.compat import Blueprint, current_app, g, jsonify, request

from ..db import many, one, run, tx
from .. import gateway
from ..errors import ApiError, require
from ..security import login_required
from ..services import ledger, payments, payouts
from ..validate import body, cents, now, phone, text

bp = Blueprint("wallet", __name__)


@bp.get("/wallet")
@login_required
def overview():
    uid = g.user["id"]
    mine = [ledger.wallet(uid), ledger.earnings(uid)]
    history = many("""SELECT t.memo, t.created_at, e.account, e.amount FROM ledger_entries e
        JOIN ledger_tx t ON t.id=e.tx_id WHERE e.account IN (?,?) AND e.unit='CR'
        ORDER BY e.id DESC LIMIT 60""", *mine)
    for h in history:
        h["account"] = h["account"].split(":")[0]
    available, waiting = ledger.withdrawable(uid)
    prov = gateway.provider()
    return jsonify(history=history, withdrawable=available, waiting=waiting, hold_days=current_app.config["PAYOUT_HOLD_DAYS"],
                   method={"mode": prov.name, "pushes": prov.pushes, "payouts": prov.payouts, "phone": g.user["phone"]},
                   library=one("""SELECT COUNT(*) AS sales, COALESCE(SUM(author_cents),0) AS earned FROM library_sales WHERE author_id=?""", uid),
                   payments=many("SELECT id,purpose,credits_cents,mzn_cents,status,failure,provider,created_at FROM payments WHERE user_id=? ORDER BY id DESC LIMIT 20", uid),
                   payouts=many("SELECT id,credits_cents,mzn_cents,destination,status,failure,needs_review,created_at FROM payouts WHERE user_id=? ORDER BY id DESC LIMIT 20", uid))


@bp.post("/payments")
@login_required
def create_payment():
    data, cfg = body(), current_app.config
    purpose = data.get("purpose")
    require(purpose in ("credits", "subscription"), "Choose credits or subscription.")
    credits = cents(data, "credits", "Credits", lo=100, hi=10_000_000) if purpose == "credits" else 0
    mzn = ledger.credits_to_mzn(credits) if credits else cfg["SUBSCRIPTION_MZN_CENTS"]
    prov = gateway.provider()
    msisdn = phone(data, "msisdn", "Phone number to charge") if data.get("msisdn") else g.user["phone"]
    typed = text(data, "reference", "Transaction ID", lo=6, hi=60).upper() if prov.name == "manual" else None
    p = payments.start(g.user, purpose, credits, mzn, msisdn, typed)
    return jsonify(id=p["id"], status=p["status"], failure=p["failure"]), 201


@bp.get("/payments/<int:payment_id>")
@login_required
def payment_status(payment_id):
    p = one("SELECT id,purpose,credits_cents,status,failure,created_at FROM payments WHERE id=? AND user_id=?", payment_id, g.user["id"])
    require(p, "Payment not found.", 404)
    return jsonify(p)


@bp.post("/webhooks/gateway")
def gateway_webhook():
    """Called by the payment provider. Public, signed. Always answers 200 for genuine, already-seen events."""
    prov = gateway.by_name("gateway")
    try:
        events = prov.parse_webhook(request.headers, request.get_data())
    except gateway.ProviderError as exc:
        current_app.logger.warning("webhook rejected: %s", exc)
        return jsonify(error="rejected"), 400
    outcomes = []
    for ev in events:
        if not payments.record_webhook("gateway", ev, ev.kind):
            outcomes.append("duplicate")
            continue
        try:
            outcome = payments.handle_event(ev)
        except ApiError as exc:
            outcome = "error: " + exc.args[0]
        run("UPDATE webhook_events SET outcome=? WHERE provider='gateway' AND event_id=?", outcome[:100], ev.id)
        outcomes.append(outcome)
    return jsonify(ok=True, outcomes=outcomes)


@bp.post("/subscription/from-earnings")
@login_required
def subscribe_from_earnings():
    cfg = current_app.config
    price = -(-cfg["SUBSCRIPTION_MZN_CENTS"] * 100 // cfg["CREDIT_PRICE_MZN_CENTS"])  # rounded up
    with tx():
        ledger.move("subscription", "Teacher subscription", ledger.earnings(g.user["id"]),
                    ledger.REVENUE_SUBS, price)
        payments.extend_subscription(g.user["id"])
    return jsonify(ok=True)


@bp.post("/earnings/to-wallet")
@login_required
def to_wallet():
    amount = cents(body(), "credits", "Credits")
    ledger.move("transfer", "Earnings moved to study credits",
                ledger.earnings(g.user["id"]), ledger.wallet(g.user["id"]), amount)
    return jsonify(ok=True)


@bp.post("/payouts")
@login_required
def request_payout():
    data = body()
    amount = cents(data, "credits", "Credits", lo=current_app.config["MIN_PAYOUT_CENTS"])
    mine = g.user["phone"]
    if gateway.provider().payouts:
        destination = phone(data, "destination", "Phone number to pay") if data.get("destination") else mine
    else:
        destination = text(data, "destination", "Mobile money number or bank account", lo=6, hi=80)
    own = bool(mine) and destination.replace(" ", "") == mine
    pid = payouts.request(g.user, amount, destination, own)
    return jsonify(id=pid, needs_review=not own), 201
