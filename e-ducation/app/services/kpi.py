"""Operational indicators for management and the Board, computed live from the ledger and tables.

Every indicator is {key, label, value, unit, prev, status, why}. `status` is green / amber / red / none
against the thresholds below; `prev` is the same measure for the period just before, for comparison.
Money: credits and MZN are stored as hundredths.
"""
from datetime import datetime, timedelta
from statistics import median

from ..core.compat import current_app

from ..db import many, one
from ..validate import now
from . import grading, ledger, room


def _grade(value, good, bad, higher=True):
    """good/bad are the thresholds for green and red; between them is amber."""
    if value is None:
        return "none"
    if higher:
        return "green" if value >= good else "red" if value < bad else "amber"
    return "green" if value <= good else "red" if value > bad else "amber"


def _pct(a, b):
    return None if not b else round(100 * a / b, 1)


def _ind(key, label, value, unit, prev=None, why="", good=None, bad=None, higher=True, status=None):
    return {"key": key, "label": label, "value": value, "unit": unit, "prev": prev, "why": why,
            "status": status or (_grade(value, good, bad, higher) if good is not None else "none")}


def _sum(sql, *args):
    return one(sql, *args)["n"] or 0


def _window(days):
    end = now() + 1  # include everything that happened this second
    return end - days * 86400, end, end - 2 * days * 86400


# -------- measures that take a time window; each returns a number or None ----------------

def gmv(lo, hi):
    return _sum("""SELECT SUM(e.amount) AS n FROM ledger_entries e JOIN ledger_tx t ON t.id=e.tx_id
        WHERE t.kind='lesson_fee' AND e.amount>0 AND e.unit='CR' AND t.created_at>=? AND t.created_at<?""", lo, hi)


def platform_fee(lo, hi):
    return _sum("""SELECT SUM(e.amount) AS n FROM ledger_entries e JOIN ledger_tx t ON t.id=e.tx_id
        WHERE e.account=? AND t.kind IN ('lesson_fee','refund') AND t.created_at>=? AND t.created_at<?""",
                ledger.REVENUE_FEES, lo, hi)


def subscription_mzn(lo, hi):
    rows = many("""SELECT e.unit, SUM(e.amount) AS n FROM ledger_entries e JOIN ledger_tx t ON t.id=e.tx_id
        WHERE e.account=? AND t.created_at>=? AND t.created_at<? GROUP BY e.unit""", ledger.REVENUE_SUBS, lo, hi)
    total = 0
    for r in rows:
        total += r["n"] if r["unit"] == "MZN" else ledger.credits_to_mzn(r["n"])
    return total


def cash_in_mzn(lo, hi):
    return -_sum("""SELECT SUM(e.amount) AS n FROM ledger_entries e JOIN ledger_tx t ON t.id=e.tx_id
        WHERE e.account='external' AND e.unit='MZN' AND t.created_at>=? AND t.created_at<?""", lo, hi)


def refunded(lo, hi):
    return _sum("""SELECT SUM(e.amount) AS n FROM ledger_entries e JOIN ledger_tx t ON t.id=e.tx_id
        WHERE t.kind='refund' AND e.account LIKE 'wallet:%' AND t.created_at>=? AND t.created_at<?""", lo, hi)


def new_users(lo, hi):
    return _sum("SELECT COUNT(*) AS n FROM users WHERE created_at>=? AND created_at<?", lo, hi)


def new_teachers(lo, hi):
    return _sum("""SELECT COUNT(*) AS n FROM (SELECT user_id, MIN(created_at) AS first FROM subscription_log
        GROUP BY user_id) WHERE first>=? AND first<?""", lo, hi)


def active_students(lo, hi):
    return _sum("""SELECT COUNT(DISTINCT b.user_id) AS n FROM bookings b JOIN lessons l ON l.id=b.lesson_id
        WHERE b.status='charged' AND l.ended_at>=? AND l.ended_at<?""", lo, hi)


def active_teachers(lo, hi):
    return _sum("SELECT COUNT(DISTINCT teacher_id) AS n FROM lessons WHERE status='ended' AND ended_at>=? AND ended_at<?", lo, hi)


def lessons_done(lo, hi):
    return _sum("SELECT COUNT(*) AS n FROM lessons WHERE status='ended' AND ended_at>=? AND ended_at<?", lo, hi)


def fill_rate(lo, hi):
    seats = one("""SELECT COUNT(b.user_id) AS taken, (SELECT SUM(c.capacity) FROM lessons l2 JOIN courses c ON c.id=l2.course_id
        WHERE l2.status='ended' AND l2.ended_at>=? AND l2.ended_at<?) AS cap FROM bookings b JOIN lessons l ON l.id=b.lesson_id
        WHERE l.status='ended' AND l.ended_at>=? AND l.ended_at<? AND b.status IN ('charged','released')""", lo, hi, lo, hi)
    return _pct(seats["taken"], seats["cap"])


def no_show(lo, hi):
    r = one("""SELECT SUM(b.status='released') AS missed, COUNT(*) AS n FROM bookings b JOIN lessons l ON l.id=b.lesson_id
        WHERE l.status='ended' AND l.ended_at>=? AND l.ended_at<? AND b.status IN ('charged','released')""", lo, hi)
    return _pct(r["missed"] or 0, r["n"])


def teacher_cancel(lo, hi):
    r = one("""SELECT SUM(status='cancelled') AS c, COUNT(*) AS n FROM lessons WHERE status IN ('ended','cancelled')
        AND starts_at>=? AND starts_at<?""", lo, hi)
    return _pct(r["c"] or 0, r["n"])


def tickets_opened(lo, hi):
    return _sum("SELECT COUNT(*) AS n FROM tickets WHERE created_at>=? AND created_at<?", lo, hi)


# -------- the scorecard ------------------------------------------------------------------

def scorecard(days=30):
    lo, hi, before = _window(days)
    cfg = current_app.config
    both = lambda fn: (fn(lo, hi), fn(before, lo))
    out = {}

    g_now, g_prev = both(gmv)
    f_now, f_prev = both(platform_fee)
    s_now, s_prev = both(subscription_mzn)
    c_now, c_prev = both(cash_in_mzn)
    r_now, r_prev = both(refunded)
    fee_mzn = ledger.credits_to_mzn(f_now)
    rev_now = fee_mzn + s_now
    rev_prev = ledger.credits_to_mzn(f_prev) + s_prev
    # Customer money held: every credit outstanding must be backed by cash.
    owed = sum(ledger.balance(a) for a in _accounts("wallet:")) + sum(ledger.balance(a) for a in _accounts("held:")) \
        + sum(ledger.balance(a) for a in _accounts("earnings:")) + sum(ledger.balance(a) for a in _accounts("payout:"))
    owed_mzn = ledger.credits_to_mzn(owed)
    paid_out = _sum("SELECT SUM(mzn_cents) AS n FROM payouts WHERE status='paid'")
    cash_est = ledger.balance("clearing:credit_sales", "MZN") + ledger.balance(ledger.REVENUE_SUBS, "MZN") - paid_out
    coverage = None if owed_mzn == 0 else round(100 * cash_est / owed_mzn, 1)
    pend = one("SELECT COALESCE(SUM(mzn_cents),0) AS n, COUNT(*) AS c FROM payouts WHERE status='pending'")
    oldest_pay = one("SELECT MIN(created_at) AS t FROM payments WHERE status='pending'")["t"]
    oldest_payout = one("SELECT MIN(created_at) AS t FROM payouts WHERE status='pending'")["t"]
    wait_h = lambda t: None if not t else round((now() - t) / 3600, 1)

    out["Money"] = [
        _ind("revenue", "Revenue", rev_now, "mzn", rev_prev, "10% lesson share plus subscriptions, in MZN."),
        _ind("gmv", "Lesson fees paid by students", g_now, "credits", g_prev, "Total value of lessons taught (before the 90/10 split)."),
        _ind("take", "Share of lesson fees kept", _pct(f_now, g_now), "pct", None, "Should sit at 10%; lower means refunds are eating it.", good=9, bad=7),
        _ind("sub_rev", "Subscription income", s_now, "mzn", s_prev, "Teachers' monthly subscriptions."),
        _ind("cash_in", "Cash received", c_now, "mzn", c_prev, "Confirmed mobile money payments."),
        _ind("coverage", "Customer money covered by cash", coverage, "pct", None,
             "Cash on hand against credits students and teachers hold. Below 100% means the school owes more than it holds.",
             good=100, bad=100),
        _ind("owed", "Credits held for customers", owed_mzn, "mzn", None, "Unspent credits, held seats and teacher earnings, valued in MZN."),
        _ind("payout_queue", "Payouts waiting", pend["n"], "mzn", None, f"{pend['c']} request(s). Teachers wait on you for this.",
             status="none" if not pend["c"] else _grade(wait_h(oldest_payout), 24, 72, higher=False)),
        _ind("payment_wait", "Oldest payment waiting for confirmation", wait_h(oldest_pay), "hours", None,
             "Students cannot book until this clears.", good=4, bad=24, higher=False),
        _ind("refund_rate", "Refund rate", _pct(r_now, g_now), "pct", _pct(r_prev, g_prev),
             "Credits refunded against lesson fees. Rising refunds usually mean quality problems.", good=2, bad=5, higher=False),
    ]

    nu, nu_p = both(new_users)
    nt, nt_p = both(new_teachers)
    as_, as_p = both(active_students)
    at, at_p = both(active_teachers)
    users_total = _sum("SELECT COUNT(*) AS n FROM users")
    subs_now = _sum("SELECT COUNT(*) AS n FROM users WHERE teacher_until>?", now())
    expiring = _sum("SELECT COUNT(*) AS n FROM users WHERE teacher_until>? AND teacher_until<?", now(), now() + 7 * 86400)
    ended = many("SELECT id, user_id FROM subscription_log WHERE ends_at>=? AND ends_at<?", lo, hi)
    renewed = sum(1 for e in ended if one("SELECT 1 FROM subscription_log WHERE user_id=? AND id>?", e["user_id"], e["id"]))
    renewal = _pct(renewed, len(ended))
    signed_booked = one("""SELECT COUNT(*) AS n, SUM(EXISTS(SELECT 1 FROM bookings b WHERE b.user_id=u.id)) AS booked
        FROM users u WHERE u.created_at>=? AND u.created_at<?""", lo, hi)
    repeat = one("""SELECT COUNT(*) AS n, SUM(c>=2) AS rep FROM (SELECT COUNT(*) AS c FROM bookings b JOIN lessons l ON l.id=b.lesson_id
        WHERE b.status='charged' AND l.ended_at>=? AND l.ended_at<? GROUP BY b.user_id)""", lo, hi)
    out["Growth"] = [
        _ind("new_users", "New accounts", nu, "count", nu_p, "People who signed up."),
        _ind("new_teachers", "New teachers", nt, "count", nt_p, "People who paid their first subscription."),
        _ind("active_students", "Active students", as_, "count", as_p, "Students who attended a paid lesson."),
        _ind("active_teachers", "Active teachers", at, "count", at_p, "Teachers who taught a lesson."),
        _ind("subscribers", "Teachers subscribed now", subs_now, "count", None, f"{expiring} subscription(s) end within 7 days."),
        _ind("renewal", "Subscription renewal rate", renewal, "pct", None, "Teachers whose subscription ended and who renewed.", good=70, bad=50),
        _ind("conversion", "Sign-ups who booked a lesson", _pct(signed_booked["booked"] or 0, signed_booked["n"]), "pct", None,
             "New accounts that reserved at least one seat.", good=30, bad=15),
        _ind("repeat", "Students attending more than once", _pct(repeat["rep"] or 0, repeat["n"]), "pct", None,
             "The best sign that lessons are worth paying for.", good=40, bad=20),
    ]

    ld, ld_p = both(lessons_done)
    fr, fr_p = both(fill_rate)
    ns, ns_p = both(no_show)
    tc, tc_p = both(teacher_cancel)
    top = many("""SELECT SUM(e.amount) AS n FROM ledger_entries e JOIN ledger_tx t ON t.id=e.tx_id
        WHERE e.account LIKE 'earnings:%' AND e.amount>0 AND t.kind='lesson_fee' AND t.created_at>=? AND t.created_at<?
        GROUP BY e.account ORDER BY n DESC""", lo, hi)
    total_top = sum(r["n"] for r in top)
    live = room.summary()
    out["Marketplace"] = [
        _ind("lessons", "Lessons taught", ld, "count", ld_p, "Completed lessons."),
        _ind("fill", "Seats filled", fr, "pct", fr_p, "Seats taken against seats offered.", good=50, bad=25),
        _ind("noshow", "Booked students who did not attend", ns, "pct", ns_p, "They are not charged, so the teacher loses the fee.", good=10, bad=25, higher=False),
        _ind("cancel", "Lessons cancelled by teachers", tc, "pct", tc_p, "Cancelled lessons against lessons scheduled.", good=5, bad=12, higher=False),
        _ind("top_teacher", "Biggest teacher's share of earnings", _pct(top[0]["n"], total_top) if top else None, "pct", None,
             "If one teacher is most of the income, losing them hurts. Not rated until three teachers have earned.",
             good=40, bad=70, higher=False, status=None if len(top) >= 3 else "none"),
        _ind("live_now", "In class right now", live["people"], "count", None, f"{live['rooms']} live classroom(s)."),
        _ind("courses", "Courses on offer", _sum("SELECT COUNT(*) AS n FROM courses"), "count", None, ""),
    ]

    att = one("""SELECT SUM(b.attendance='present') AS p, COUNT(*) AS n FROM bookings b JOIN lessons l ON l.id=b.lesson_id
        WHERE l.status='ended' AND l.ended_at>=? AND l.ended_at<? AND b.status IN ('charged','released')""", lo, hi)
    scores = []
    for a in many("SELECT id FROM assessments WHERE released=1 AND closes_at>=? AND closes_at<?", lo, hi):
        for t in many("SELECT id FROM attempts WHERE assessment_id=? AND status!='in_progress'", a["id"]):
            s = grading.score(t["id"])
            if s["total"]:
                scores.append(100 * s["got"] / s["total"])
    lib = one("""SELECT (SELECT COUNT(*) FROM library_items WHERE removed=0) AS items,
        (SELECT COUNT(*) FROM library_items WHERE created_at>=? AND created_at<?) AS added,
        (SELECT COUNT(*) FROM library_demand WHERE day>=?) AS use,
        (SELECT COUNT(*) FROM reports WHERE status='open') AS reports""", lo, hi, datetime.fromtimestamp(lo, cfg["TIMEZONE"]).date().isoformat())
    out["Learning"] = [
        _ind("attendance", "Attendance", _pct(att["p"] or 0, att["n"]), "pct", None, "Booked students who attended long enough to be billed.", good=75, bad=55),
        _ind("avg_score", "Average assessment score", round(sum(scores) / len(scores), 1) if scores else None, "pct", None,
             f"{len(scores)} marked submission(s) released this period."),
        _ind("assessments", "Assessments set", _sum("SELECT COUNT(*) AS n FROM assessments WHERE closes_at>=? AND closes_at<?", lo, hi), "count", None, ""),
        _ind("library_items", "Works in the library", lib["items"], "count", None, f"{lib['added']} added this period."),
        _ind("library_use", "Library opens and downloads", lib["use"], "count", None, "One count per person, per work, per day."),
        _ind("library_reports", "Library reports open", lib["reports"], "count", None, "Possible copyright or quality problems.", good=0, bad=5, higher=False),
    ]

    q = one("""SELECT COUNT(*) AS n, AVG(tier) AS tier, AVG(loss) AS loss, SUM(tier<=1) AS low,
        COUNT(DISTINCT lesson_id) AS lessons FROM quality_samples WHERE created_at>=? AND created_at<?""", lo, hi)
    hit = _sum("""SELECT COUNT(DISTINCT lesson_id) AS n FROM quality_samples WHERE tier<=1 AND created_at>=? AND created_at<?""", lo, hi)
    rtts = [r["rtt"] for r in many("SELECT rtt FROM quality_samples WHERE rtt IS NOT NULL AND created_at>=? AND created_at<?", lo, hi)]
    backlog = _sum("SELECT COUNT(*) AS n FROM recordings WHERE status='recording' AND lesson_id IN (SELECT id FROM lessons WHERE status='ended' AND ended_at<?)", now() - 6 * 3600)
    out["Class quality"] = [
        _ind("avg_tier", "Average picture level (0 sound, 4 full)", round(q["tier"], 1) if q["n"] else None, "level", None, "How good the picture could be, averaged over all students.", good=2.5, bad=1.5),
        _ind("low_share", "Time on slides or sound only", _pct(q["low"] or 0, q["n"]), "pct", None, "Students whose network could not carry video.", good=15, bad=35, higher=False),
        _ind("hit_lessons", "Lessons where someone dropped to slides or sound", _pct(hit, q["lessons"]), "pct", None, "", good=20, bad=45, higher=False),
        _ind("loss", "Average packet loss", round(100 * q["loss"], 1) if q["n"] and q["loss"] is not None else None, "pct", None, "Lost data on the way to students.", good=3, bad=8, higher=False),
        _ind("rtt", "Typical delay", round(median(rtts)) if rtts else None, "ms", None, "Round trip between teacher and student.", good=300, bad=800, higher=False),
        _ind("rec_backlog", "Recordings stuck uploading", backlog, "count", None, "Teacher's device still holds the file.", good=0, bad=3, higher=False),
    ]

    to, to_p = both(tickets_opened)
    firsts, resolves, breaches, answered = [], [], 0, 0
    for t in many("SELECT * FROM tickets WHERE created_at>=? AND created_at<?", lo, hi):
        if t["first_response_at"]:
            firsts.append(t["first_response_at"] - t["created_at"])
        if t["resolved_at"]:
            resolves.append(t["resolved_at"] - t["created_at"])
        limit = cfg["SLA_FIRST_RESPONSE_HOURS"] * 3600
        late = (t["first_response_at"] or now()) - t["created_at"] > limit
        breaches += 1 if late else 0
        answered += 1
    csat = one("SELECT AVG(rating) AS a, COUNT(rating) AS n FROM tickets WHERE rating IS NOT NULL AND created_at>=? AND created_at<?", lo, hi)
    backlog_t = one("SELECT COUNT(*) AS n, MIN(created_at) AS oldest FROM tickets WHERE status IN ('open','waiting_staff')")
    h = lambda secs: round(secs / 3600, 1)
    out["Customer service"] = [
        _ind("tickets", "Tickets opened", to, "count", to_p, "Help requests from students and teachers."),
        _ind("backlog", "Tickets waiting for us", backlog_t["n"], "count", None, "", good=10, bad=30, higher=False),
        _ind("first_resp", "Typical time to first reply", h(median(firsts)) if firsts else None, "hours", None,
             f"Target: {cfg['SLA_FIRST_RESPONSE_HOURS']} hours.", good=cfg["SLA_FIRST_RESPONSE_HOURS"], bad=cfg["SLA_FIRST_RESPONSE_HOURS"] * 3, higher=False),
        _ind("resolve", "Typical time to resolve", h(median(resolves)) if resolves else None, "hours", None,
             f"Target: {cfg['SLA_RESOLUTION_HOURS']} hours.", good=cfg["SLA_RESOLUTION_HOURS"], bad=cfg["SLA_RESOLUTION_HOURS"] * 2, higher=False),
        _ind("sla", "Tickets answered late", _pct(breaches, answered), "pct", None, "Share that missed the first-reply target.", good=10, bad=25, higher=False),
        _ind("csat", "Customer rating (1 to 5)", round(csat["a"], 2) if csat["n"] else None, "score", None, f"{csat['n']} rating(s).", good=4.2, bad=3.5),
        _ind("per100", "Tickets per 100 lessons", round(100 * to / ld, 1) if ld else None, "count", None, "Support load as the school grows.", good=15, bad=40, higher=False),
    ]
    chats = many("SELECT status, created_at, first_reply_at, rating FROM chats WHERE created_at>=? AND created_at<?", lo, hi)
    waits = [c["first_reply_at"] - c["created_at"] for c in chats if c["first_reply_at"]]
    ignored = sum(1 for c in chats if not c["first_reply_at"] and c["status"] == "closed")
    rated = [c["rating"] for c in chats if c["rating"]]
    now_waiting = one("SELECT COUNT(*) n, MIN(created_at) oldest FROM chats WHERE status='waiting'")
    out["Customer service"] += [
        _ind("chats", "Live chats started", len(chats), "count", None, "People who asked for help in real time."),
        _ind("chat_waiting", "Chats waiting right now", now_waiting["n"], "count", None, "", good=0, bad=3, higher=False),
        _ind("chat_wait", "Typical wait for a live agent", round(median(waits) / 60, 1) if waits else None, "minutes", None,
             "Time until the first human reply.", good=3, bad=10, higher=False),
        _ind("chat_missed", "Chats that ended with no reply", _pct(ignored, len(chats)), "pct", None, "Visitors we never answered.", good=5, bad=20, higher=False),
        _ind("chat_csat", "Live chat rating (1 to 5)", round(sum(rated) / len(rated), 2) if rated else None, "score", None, f"{len(rated)} rating(s).", good=4.2, bad=3.5),
    ]
    return {"days": days, "since": lo, "groups": out}


def _accounts(prefix):
    return [r["account"] for r in many("SELECT DISTINCT account FROM ledger_entries WHERE account LIKE ?", prefix + "%")]


def series(days=30):
    """Daily numbers for the charts."""
    zone = current_app.config["TIMEZONE"]
    start = (datetime.now(zone) - timedelta(days=days - 1)).replace(hour=0, minute=0, second=0, microsecond=0)
    lo = int(start.timestamp())
    offset = int(start.utcoffset().total_seconds())
    labels = [(start + timedelta(days=i)).strftime("%d %b") for i in range(days)]

    def daily(sql, *args):
        out = [0] * days
        for r in many(sql, *args):
            i = int(r["d"]) - (lo + offset) // 86400
            if 0 <= i < days:
                out[i] = r["n"] or 0
        return out

    day = "(CAST({col} AS INTEGER) + %d) / 86400" % offset
    return {
        "labels": labels,
        "revenue": daily(f"""SELECT {day.format(col='t.created_at')} AS d, SUM(CASE WHEN e.unit='CR' THEN e.amount*{current_app.config['CREDIT_PRICE_MZN_CENTS']}/100 ELSE e.amount END) AS n
            FROM ledger_entries e JOIN ledger_tx t ON t.id=e.tx_id WHERE e.account IN ('revenue:lesson_fees','revenue:subscriptions')
            AND t.created_at>=? GROUP BY d""", lo),
        "signups": daily(f"SELECT {day.format(col='created_at')} AS d, COUNT(*) AS n FROM users WHERE created_at>=? GROUP BY d", lo),
        "lessons": daily(f"SELECT {day.format(col='ended_at')} AS d, COUNT(*) AS n FROM lessons WHERE status='ended' AND ended_at>=? GROUP BY d", lo),
        "tickets": daily(f"SELECT {day.format(col='created_at')} AS d, COUNT(*) AS n FROM tickets WHERE created_at>=? GROUP BY d", lo),
    }
