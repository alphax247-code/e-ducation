"""Consistent backups of the database and uploaded files, with retention and a restore check."""
import os
import shutil
import sqlite3
import tarfile
import time

from ..core.compat import current_app


def backup_dir():
    d = current_app.config["BACKUP_DIR"]
    os.makedirs(d, exist_ok=True)
    return d


def make_backup():
    """Use SQLite's online backup so a busy database is copied in a consistent state, then pack it with the uploads."""
    data = current_app.config["DATA_DIR"]
    stamp = time.strftime("%Y%m%d-%H%M%S")
    work = os.path.join(backup_dir(), f".work-{stamp}")
    os.makedirs(work, exist_ok=True)
    src, dst = sqlite3.connect(os.path.join(data, "education.db")), sqlite3.connect(os.path.join(work, "education.db"))
    try:
        src.backup(dst)
    finally:
        dst.close(); src.close()
    out = os.path.join(backup_dir(), f"edu-{stamp}.tar.gz")
    with tarfile.open(out, "w:gz") as tar:
        tar.add(os.path.join(work, "education.db"), arcname="education.db")
        for sub in ("files", "uploads"):
            p = os.path.join(data, sub)
            if os.path.isdir(p):
                tar.add(p, arcname=sub)
    shutil.rmtree(work, ignore_errors=True)
    prune()
    return out


def prune():
    keep = current_app.config["BACKUP_KEEP"]
    files = sorted(f for f in os.listdir(backup_dir()) if f.startswith("edu-") and f.endswith(".tar.gz"))
    for f in files[:-keep] if keep > 0 else []:
        os.remove(os.path.join(backup_dir(), f))


def latest():
    files = sorted(f for f in os.listdir(backup_dir()) if f.startswith("edu-") and f.endswith(".tar.gz"))
    return os.path.join(backup_dir(), files[-1]) if files else None


def verify(path):
    """Unpack into a scratch folder and run SQLite's integrity check, so a backup is known to restore before it is needed."""
    scratch = path + ".check"
    shutil.rmtree(scratch, ignore_errors=True)
    os.makedirs(scratch)
    try:
        with tarfile.open(path) as tar:
            for m in tar.getmembers():
                target = os.path.realpath(os.path.join(scratch, m.name))
                if not target.startswith(os.path.realpath(scratch) + os.sep) or m.issym() or m.islnk():
                    raise ValueError("Unsafe path in backup.")
            tar.extractall(scratch)
        conn = sqlite3.connect(os.path.join(scratch, "education.db"))
        try:
            ok = conn.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
            users = conn.execute("SELECT COUNT(*) FROM users").fetchone()[0]
        finally:
            conn.close()
        return {"ok": ok, "users": users}
    finally:
        shutil.rmtree(scratch, ignore_errors=True)


def restore(path):
    """Put a backup back. The app must be stopped. The current database is kept next to it as education.db.before-restore."""
    check = verify(path)
    if not check["ok"]:
        raise ValueError("The backup failed its integrity check.")
    data = current_app.config["DATA_DIR"]
    db = os.path.join(data, "education.db")
    if os.path.exists(db):
        shutil.copy2(db, db + ".before-restore")
    for ext in ("-wal", "-shm"):
        if os.path.exists(db + ext):
            os.remove(db + ext)
    with tarfile.open(path) as tar:
        tar.extractall(data)
    return check


def due(current):
    hours = current_app.config["BACKUP_HOURS"]
    last = latest()
    return hours > 0 and (not last or current - os.path.getmtime(last) >= hours * 3600)
