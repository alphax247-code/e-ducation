import os

from flask import current_app

from app.services import backup
from test_money_v4 import db, give


def test_export_and_delete(app, make):
    u, other = make("me@x.test", "Me Person"), make("o@x.test", "Other Person")
    ex = u.get("/me/export").json
    assert ex["profile"]["email"] == "me@x.test" and "password_hash" not in str(ex)
    give(app, u.id, 500)
    assert u.post("/me/delete", {"password": "password123", "confirm": "delete my account"}).status_code == 409   # credits left
    db(app, "DELETE FROM ledger_entries")
    assert u.post("/me/delete", {"password": "wrong-pass", "confirm": "delete my account"}).status_code == 403
    assert u.post("/me/delete", {"password": "password123", "confirm": "yes"}).status_code == 400
    assert u.post("/me/delete", {"password": "password123", "confirm": "delete my account"}).status_code == 200
    assert u.get("/me").json is None                                                    # signed out
    assert u.post("/login", {"email": "me@x.test", "phone": u.phone, "password": "password123"}).status_code >= 400
    assert other.get("/me").json["name"] == "Other Person"


def test_backup_verify_restore(app, make):
    make("keep@x.test", "Keep Me")
    with app.app_context():
        path = backup.make_backup()
        assert os.path.exists(path) and backup.verify(path) == {"ok": True, "users": 1}
        for _ in range(3):
            current_app.config["BACKUP_KEEP"] = 2
            os.utime(path, (1, 1))              # age it so names differ is not needed; prune keeps the newest names
            backup.make_backup()
        assert len([f for f in os.listdir(backup.backup_dir()) if f.endswith(".tar.gz")]) <= 2
        db(app, "DELETE FROM users")
        newest = backup.latest()
        assert backup.restore(newest)["users"] == 1
    import sqlite3
    c = sqlite3.connect(app.config["DATA_DIR"] + "/education.db")
    assert c.execute("SELECT COUNT(*) FROM users").fetchone()[0] == 1
