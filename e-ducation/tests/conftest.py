import io
import os
import sys
import time

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))
from app import create_app  # noqa: E402

H = {"X-EDU": "1"}


_phones = iter(range(840000001, 849999999))


class User:
    def __init__(self, app, email, name):
        self.c = app.test_client()
        self.email, self.phone = email, f"+{next(_phones) + 258000000000 - 840000000 + 840000000 - 258000000000}"
        self.phone = "+258" + str(next(_phones))
        r = self.post("/register", {"email": email, "phone": self.phone, "name": name, "password": "password123", "accept": "yes"})
        assert r.status_code == 201, r.json
        from app import notify
        mine = [m for m in notify.SENT if m["to"] in (email, self.phone)]
        import re
        code = lambda ch: re.search(r"\b(\d{6})\b", [m for m in mine if m["channel"] == ch][-1]["body"]).group(1)
        r = self.post("/register/verify", {"email": email, "phone": self.phone, "email_code": code("email"), "phone_code": code("phone")})
        assert r.status_code == 200, r.json
        self.id = r.json["id"]

    def get(self, path):
        return self.c.get("/api" + path)

    def post(self, path, data=None):
        return self.c.post("/api" + path, json=data or {}, headers=H)

    def upload(self, path, fields, name, content):
        return self.c.post("/api" + path, data={**fields, "file": (io.BytesIO(content), name)},
                           headers=H, content_type="multipart/form-data")

    def me(self):
        return self.get("/me").json

    def subscribe(self):
        assert self.post("/payments", {"purpose": "subscription"}).status_code == 201

    def buy(self, credits):
        assert self.post("/payments", {"purpose": "credits", "credits": credits}).status_code == 201

    def course(self, price="10", capacity=5):
        r = self.post("/courses", {
            "title": "Algebra basics", "subject": "Algebra", "category": "Mathematics", "level": "Secondary",
            "language": "English", "description": "Linear equations from the ground up.",
            "experience": "Five years of tutoring secondary students.",
            "syllabus": "Variables, equations, graphs and practice.", "price": price, "capacity": capacity})
        assert r.status_code == 201, r.json
        return r.json["id"]

    def lesson(self, course, offset=60, minutes=60):
        return self.post(f"/courses/{course}/lessons",
                         {"title": "Lesson", "starts_at": int(time.time()) + offset, "duration_min": minutes})


@pytest.fixture
def app(tmp_path):
    from app import notify
    notify.SENT.clear()
    from app import security
    security._failures.clear()
    return create_app({"DATA_DIR": str(tmp_path), "PAYMENTS_MODE": "sandbox", "RUN_JOBS": False,
                       "TESTING": True, "STAFF_2FA": False, "NOTIFY_CAPTURE": True})


@pytest.fixture
def make(app):
    return lambda email, name="Person": User(app, email, name)


class Staff:
    def __init__(self, app, email, name, dept):
        import sqlite3
        from werkzeug.security import generate_password_hash
        conn = sqlite3.connect(app.config["DATA_DIR"] + "/education.db")
        self.id = conn.execute("INSERT INTO staff(email,name,department,password_hash,created_at) VALUES (?,?,?,?,?)",
                               (email, name, dept, generate_password_hash("staffpassword1"), int(time.time()))).lastrowid
        conn.commit(); conn.close()
        self.c = app.test_client()
        r = self.c.post("/api/staff/login", json={"email": email, "password": "staffpassword1"}, headers=H)
        assert r.status_code == 200, r.json

    def get(self, path):
        return self.c.get("/api" + path)

    def post(self, path, data=None):
        return self.c.post("/api" + path, json=data or {}, headers=H)


@pytest.fixture
def staff(app):
    return lambda dept, email=None: Staff(app, email or f"{dept}@x.test", dept.title(), dept)
