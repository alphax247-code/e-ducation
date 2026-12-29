"""Every movement of money or credits goes through post()."""
from ..core.compat import current_app

from ..db import one, tx
from ..errors import require
from ..validate import now

REVENUE_FEES = "revenue:lesson_fees"
REVENUE_SUBS = "revenue:subscriptions"
REVENUE_LIBRARY = "revenue:library_fees"
EXTERNAL = "external"
# Accounts that may never go below zero.
_PROTECTED = ("wallet:", "held:", "earnings:", "payout:", "holder:", "holderpay:", "school:", "schoolpay:")


def wallet(uid):
    return f"wallet:{uid}"


def held(uid):
    return f"held:{uid}"


def earnings(uid):
    return f"earnings:{uid}"


def payout(uid):
    return f"payout:{uid}"


def holder(hid):
    return f"holder:{hid}"


def holder_payout(hid):
    return f"holderpay:{hid}"


def balance(account, unit="CR"):
    return one("SELECT COALESCE(SUM(amount),0) AS b FROM ledger_entries WHERE account=? AND unit=?",
               account, unit)["b"]


def post(kind, memo, lines, ref=None):
    """lines: [(account, unit, signed_amount)]. `ref` makes an operation happen at most once."""
    totals = {}
    for _, unit, amount in lines:
        totals[unit] = totals.get(unit, 0) + amount
    assert all(v == 0 for v in totals.values()), f"unbalanced transaction: {totals}"
    with tx() as conn:
        tx_id = conn.execute("INSERT INTO ledger_tx(kind,ref,memo,created_at) VALUES (?,?,?,?)",
                             (kind, ref, memo, now())).lastrowid
        for account, unit, amount in lines:
            if amount:
                conn.execute("INSERT INTO ledger_entries(tx_id,account,unit,amount) VALUES (?,?,?,?)",
                             (tx_id, account, unit, amount))
        for account, unit, amount in lines:
            if amount < 0 and account.startswith(_PROTECTED):
                require(balance(account, unit) >= 0, "Not enough balance for this.", 402)


def move(kind, memo, source, target, amount, ref=None):
    post(kind, memo, [(source, "CR", -amount), (target, "CR", amount)], ref)


def split(amount):
    """90/10 split. Any rounding remainder (under 0.01 credit) goes to the platform."""
    teacher = amount * current_app.config["TEACHER_SHARE_PERCENT"] // 100
    return teacher, amount - teacher


def charge(source, teacher_id, amount, memo, ref):
    teacher, fee = split(amount)
    post("lesson_fee", memo, [(source, "CR", -amount), (earnings(teacher_id), "CR", teacher),
                              (REVENUE_FEES, "CR", fee)], ref)


def credits_to_mzn(credit_cents):
    return credit_cents * current_app.config["CREDIT_PRICE_MZN_CENTS"] // 100


def school(sid):
    return f"school:{sid}"


def school_payout(sid):
    return f"schoolpay:{sid}"


def library_sale(buyer_id, item, memo, ref, source=None):
    """Split one library purchase. Platform fee first; the rest goes to the author and/or the rights holder.
    Returns (fee, author_part, holder_part). Rounding remainders stay with the author, or the platform if there is none."""
    price = item["price_cents"]
    fee = price * current_app.config["LIBRARY_PLATFORM_PERCENT"] // 100
    net = price - fee
    holder_part = net * item["holder_percent"] // 100 if item["holder_id"] else 0
    author_part = net - holder_part
    lines = [(source or wallet(buyer_id), "CR", -price), (REVENUE_LIBRARY, "CR", fee)]
    if item.get("school_id"):      # a school's own work: after the platform fee, the school receives it
        lines.append((school(item["school_id"]), "CR", net))
        post("library_sale", memo, lines, ref)
        return fee, net, 0
    if item["holder_id"]:
        lines.append((holder(item["holder_id"]), "CR", holder_part))
    if item["holder_percent"] >= 100 or not item["author_id"]:
        lines[1] = (REVENUE_LIBRARY, "CR", fee + author_part)   # no author is entitled to a share
        author_part = 0
    else:
        lines.append((earnings(item["author_id"]), "CR", author_part))
    post("library_sale", memo, lines, ref)
    return lines[1][2], author_part, holder_part


def withdrawable(user_id):
    """Earnings that are old enough to withdraw. Anything received within the hold period waits."""
    cfg = current_app.config
    bal = balance(earnings(user_id))
    cutoff = now() - cfg["PAYOUT_HOLD_DAYS"] * 86400
    recent = one("""SELECT COALESCE(SUM(e.amount),0) AS n FROM ledger_entries e JOIN ledger_tx t ON t.id=e.tx_id
                    WHERE e.account=? AND e.unit='CR' AND e.amount>0 AND t.created_at>?""", earnings(user_id), cutoff)["n"]
    return max(0, bal - recent), min(bal, recent)
