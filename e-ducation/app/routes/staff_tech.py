"""Tech: system health, ledger reconciliation, class quality, incidents, backups."""
import os
import shutil
import time

from ..core.compat import Blueprint, current_app, g, jsonify

from .. import jobs
from ..db import connect, many, one, run, tx
from ..errors import require
from ..services import ledger, room
from ..staffsec import audit, staff_required
from ..validate import body, integer, now, text

bp = Blueprint("staff_tech", __name__)
STARTED = time.time()
TECH = ("tech",)


def _size(path):
    total = 0
    for root, _, names in os.walk(path):
        total += sum(os.path.getsize(os.path.join(root, n)) for n in names if os.path.exists(os.path.join(root, n)))
    return total


def reconcile():
    checks = []

    def add(name, ok, detail=""):
        checks.append({"name": name, "ok": bool(ok), "detail": detail})

    unit = many("SELECT unit, SUM(amount) AS n FROM ledger_entries GROUP BY unit")
    add("Every transaction balances (credits and MZN each sum to zero)", all(u["n"] == 0 for u in unit),
        ", ".join(f"{u['unit']}: {u['n']}" for u in unit if u["n"]))
    neg = many("""SELECT account, SUM(amount) AS n FROM ledger_entries WHERE unit='CR' AND (account LIKE 'wallet:%' OR account LIKE 'held:%'
        OR account LIKE 'earnings:%' OR account LIKE 'payout:%') GROUP BY account HAVING n<0""")
    add("No customer account is below zero", not neg, ", ".join(r["account"] for r in neg[:5]))
    held = many("""SELECT u.id, COALESCE((SELECT SUM(amount) FROM ledger_entries WHERE account='held:'||u.id AND unit='CR'),0) AS ledger_held,
        COALESCE((SELECT SUM(price_cents) FROM bookings WHERE user_id=u.id AND status='held'),0) AS seats FROM users u""")
    off = [r for r in held if r["ledger_held"] != r["seats"]]
    add("Credits on hold match reserved seats", not off, ", ".join(f"user {r['id']}" for r in off[:5]))
    stuck = many("SELECT id FROM lessons WHERE status IN ('scheduled','live') AND starts_at + duration_min*60 + 7200 < ?", now())
    add("No lesson is stuck open after it should have ended", not stuck, ", ".join(f"lesson {r['id']}" for r in stuck[:5]))
    orphan = many("""SELECT p.id FROM payments p WHERE p.status='confirmed' AND NOT EXISTS (SELECT 1 FROM ledger_tx t WHERE t.ref='payment:'||p.id)""")
    add("Every confirmed payment has a ledger entry", not orphan, ", ".join(f"payment {r['id']}" for r in orphan[:5]))
    paid = one("SELECT COALESCE(SUM(credits_cents),0) AS n FROM payouts WHERE status='pending'")["n"]
    inbox = sum(ledger.balance(f"payout:{r['user_id']}") for r in many("SELECT DISTINCT user_id FROM payouts"))
    add("Pending payouts match money set aside for them", inbox == paid, f"set aside {inbox}, pending {paid}")
    return checks


@bp.get("/staff/tech/health")
@staff_required("tech", "management", write=False)
def health():
    cfg = current_app.config
    data = cfg["DATA_DIR"]
    disk = shutil.disk_usage(data)
    errors = many("SELECT * FROM error_log ORDER BY id DESC LIMIT 15")
    live = room.summary()
    return jsonify(
        uptime=int(time.time() - STARTED), jobs_last=jobs.LAST, rooms=live,
        db_bytes=os.path.getsize(os.path.join(data, "education.db")), files_bytes=_size(os.path.join(data, "files")),
        recordings_bytes=_size(os.path.join(data, "recordings")), disk_free=disk.free, disk_total=disk.total,
        errors_24h=one("SELECT COUNT(*) AS n FROM error_log WHERE created_at>?", now() - 86400)["n"], errors=errors,
        turn_configured=bool(cfg["TURN_URL"]), payments_mode=cfg["PAYMENTS_MODE"],
        backups=sorted(os.listdir(os.path.join(data, "backups")), reverse=True)[:10] if os.path.isdir(os.path.join(data, "backups")) else [])


@bp.get("/staff/tech/reconcile")
@staff_required("tech", "management", write=False)
def run_reconcile():
    return jsonify(checks=reconcile())


@bp.get("/staff/tech/quality")
@staff_required("tech", "support", "management", write=False)
def quality():
    return jsonify(many("""SELECT q.lesson_id, l.title, l.starts_at, COUNT(DISTINCT q.user_id) AS students, ROUND(AVG(q.tier),1) AS tier,
        ROUND(100*AVG(q.loss),1) AS loss, ROUND(AVG(q.rtt)) AS rtt, SUM(q.tier<=1) AS low, COUNT(*) AS samples
        FROM quality_samples q JOIN lessons l ON l.id=q.lesson_id WHERE q.created_at>? GROUP BY q.lesson_id
        ORDER BY l.starts_at DESC LIMIT 40""", now() - 14 * 86400))


@bp.post("/staff/tech/backup")
@staff_required(*TECH)
def backup():
    folder = os.path.join(current_app.config["DATA_DIR"], "backups")
    os.makedirs(folder, exist_ok=True)
    name = time.strftime("education-%Y%m%d-%H%M%S.db")
    import sqlite3
    source = connect(current_app.config["DATA_DIR"])
    target = sqlite3.connect(os.path.join(folder, name))
    source.backup(target)
    target.close()
    source.close()
    for old in sorted(os.listdir(folder))[:-14]:
        os.remove(os.path.join(folder, old))
    audit("backup", name)
    return jsonify(name=name), 201


@bp.get("/staff/incidents")
@staff_required("tech", "management", "support", write=False)
def incidents():
    rows = many("""SELECT i.*, s.name AS opened_by_name FROM incidents i JOIN staff s ON s.id=i.opened_by
                   ORDER BY (i.status='resolved'), i.created_at DESC LIMIT 60""")
    for r in rows:
        r["updates"] = many("SELECT u.body, u.created_at, s.name FROM incident_updates u JOIN staff s ON s.id=u.staff_id WHERE incident_id=? ORDER BY u.id", r["id"])
    return jsonify(rows)


@bp.post("/staff/incidents")
@staff_required("tech", "management", "support")
def open_incident():
    data = body()
    require(data.get("severity") in ("minor", "major", "critical"), "Choose a severity.")
    iid = run("INSERT INTO incidents(title,severity,impact,opened_by,created_at) VALUES (?,?,?,?,?)",
              text(data, "title", lo=5, hi=150), data["severity"], text(data, "impact", "Who is affected and how", lo=5, hi=1000),
              g.staff["id"], now()).lastrowid
    audit("incident_opened", f"incident {iid}", data["severity"])
    return jsonify(id=iid), 201


@bp.post("/staff/incidents/<int:incident_id>/update")
@staff_required("tech", "management")
def update_incident(incident_id):
    data = body()
    with tx():
        i = one("SELECT * FROM incidents WHERE id=?", incident_id)
        require(i, "Incident not found.", 404)
        run("INSERT INTO incident_updates(incident_id,staff_id,body,created_at) VALUES (?,?,?,?)",
            incident_id, g.staff["id"], text(data, "body", "Update", hi=2000), now())
        if data.get("status") in ("open", "monitoring", "resolved"):
            run("UPDATE incidents SET status=?, resolved_at=? WHERE id=?", data["status"], now() if data["status"] == "resolved" else None, incident_id)
    audit("incident_updated", f"incident {incident_id}", data.get("status", ""))
    return jsonify(ok=True)
