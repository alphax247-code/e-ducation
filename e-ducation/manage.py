"""Operator commands.  Create the first Board account:

    python manage.py create-staff you@example.com "Your Name" board
"""
import getpass
import os
import sys

from werkzeug.security import generate_password_hash

from app import create_app
from app.db import connect
from app.staffsec import DEPARTMENTS


def backups(argv):
    """python manage.py backup | verify [FILE] | restore FILE   (stop the app before restore)"""
    app = create_app({"RUN_JOBS": False})
    from app.services import backup
    with app.app_context():
        if argv[1] == "backup":
            path = backup.make_backup()
            print("Saved", path, backup.verify(path))
        elif argv[1] == "verify":
            path = argv[2] if len(argv) > 2 else backup.latest()
            sys.exit("No backup found." if not path else print(path, backup.verify(path)) or 0)
        else:
            if len(argv) < 3:
                sys.exit("Usage: python manage.py restore FILE")
            print("Restored", backup.restore(argv[2]), "- the previous database is kept as education.db.before-restore")


def main(argv):
    if len(argv) > 1 and argv[1] in ("backup", "verify", "restore"):
        return backups(argv)
    if len(argv) < 5 or argv[1] != "create-staff" or argv[4] not in DEPARTMENTS:
        sys.exit(f"Usage: python manage.py create-staff EMAIL NAME {{{'|'.join(DEPARTMENTS)}}} | backup | verify [FILE] | restore FILE")
    password = os.getenv("EDU_ADMIN_PASSWORD")      # the installer passes it this way; otherwise ask
    if password is None:
        password = getpass.getpass("Password (at least 10 characters): ")
        if password != getpass.getpass("Repeat password: "):
            sys.exit("Passwords must match.")
    if len(password) < 10:
        sys.exit("The password needs at least 10 characters.")
    app = create_app({"RUN_JOBS": False})
    conn = connect(app.config["DATA_DIR"])
    import time
    if conn.execute("SELECT 1 FROM staff WHERE email=?", (argv[2].lower(),)).fetchone():
        sys.exit("That staff account already exists.")
    conn.execute("INSERT INTO staff(email,name,department,password_hash,created_at) VALUES (?,?,?,?,?)",
                 (argv[2].lower(), argv[3], argv[4], generate_password_hash(password), int(time.time())))
    conn.commit()
    print("Created. They will be asked to set up two-step sign-in at first login.")


main(sys.argv)
