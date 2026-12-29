import re

from app import notify

H = {"X-EDU": "1"}


def codes(email, phone):
    out = {}
    for m in notify.SENT:
        found = re.search(r"\b(\d{6})\b", m["body"])
        if found and m["to"] == email:
            out["email"] = found.group(1)
        if found and m["to"] == phone:
            out["phone"] = found.group(1)
    return out


def post(c, path, data):
    return c.post("/api" + path, json=data, headers=H)


SIGNUP = {"name": "Maria Chivambo", "email": "maria@x.test", "phone": "84 123 4567", "password": "longpassword1", "accept": "yes"}


def test_phone_is_normalised_and_required(app):
    c = app.test_client()
    assert post(c, "/register", {**SIGNUP, "phone": ""}).status_code == 400
    assert post(c, "/register", {**SIGNUP, "phone": "12ab"}).status_code == 400
    assert post(c, "/register", {**SIGNUP, "email": ""}).status_code == 400
    assert post(c, "/register", {**SIGNUP, "accept": ""}).status_code == 400
    r = post(c, "/register", SIGNUP)
    assert r.status_code == 201 and r.json["phone"] == "+258841234567"
    assert {m["to"] for m in notify.SENT} == {"maria@x.test", "+258841234567"}          # one code to each channel


def test_signup_needs_both_codes_and_cannot_log_in_before(app):
    c = app.test_client()
    post(c, "/register", SIGNUP)
    got = codes("maria@x.test", "+258841234567")
    login = {"email": "maria@x.test", "phone": "+258841234567", "password": "longpassword1"}
    assert post(c, "/login", login).status_code == 403                                   # not verified yet
    assert post(c, "/register/verify", {**login, "email_code": got["email"], "phone_code": "000000"}).status_code == 400
    assert c.get("/api/me").json is None
    ok = post(c, "/register/verify", {**login, "email_code": got["email"], "phone_code": got["phone"]})
    assert ok.status_code == 200 and c.get("/api/me").json["email"] == "maria@x.test"
    assert post(app.test_client(), "/login", login).status_code == 200


def test_code_expires_after_five_wrong_tries(app):
    c = app.test_client()
    post(c, "/register", SIGNUP)
    got = codes("maria@x.test", "+258841234567")
    base = {"email": "maria@x.test", "phone": "+258841234567"}
    for _ in range(5):
        post(c, "/register/verify", {**base, "email_code": "111111", "phone_code": "222222"})
    assert post(c, "/register/verify", {**base, "email_code": got["email"], "phone_code": got["phone"]}).status_code == 400


def test_login_requires_email_and_phone_to_match_one_account(app, make):
    u = make("u@x.test")
    other = make("o@x.test")
    c = app.test_client()
    assert post(c, "/login", {"email": "u@x.test", "phone": u.phone, "password": "password123"}).status_code == 200
    assert post(app.test_client(), "/login", {"email": "u@x.test", "password": "password123"}).status_code == 400        # phone missing
    assert post(app.test_client(), "/login", {"email": "u@x.test", "phone": other.phone, "password": "password123"}).status_code == 401
    assert post(app.test_client(), "/login", {"email": "u@x.test", "phone": u.phone, "password": "nope"}).status_code == 401


def test_duplicate_contacts_are_refused(app, make):
    u = make("u@x.test")
    c = app.test_client()
    assert post(c, "/register", {**SIGNUP, "email": "u@x.test"}).status_code == 409
    assert post(c, "/register", {**SIGNUP, "phone": u.phone}).status_code == 409
    assert post(c, "/register", {**SIGNUP, "phone": "+258" + u.phone[4:].replace("84", "85", 1)}).status_code == 201


def test_unverified_signup_can_be_retried_with_new_codes(app):
    c = app.test_client()
    post(c, "/register", SIGNUP)
    app.config["OTP_RESEND_SECONDS"] = 0
    assert post(c, "/register", {**SIGNUP, "password": "anotherpass99"}).status_code == 201
    got = codes("maria@x.test", "+258841234567")
    base = {"email": "maria@x.test", "phone": "+258841234567"}
    assert post(c, "/register/verify", {**base, "email_code": got["email"], "phone_code": got["phone"]}).status_code == 200
    assert post(app.test_client(), "/login", {**base, "password": "anotherpass99"}).status_code == 200


def test_password_recovery_needs_both_codes_and_hides_unknown_accounts(app, make):
    u = make("u@x.test")
    c = app.test_client()
    notify.SENT.clear()
    unknown = post(c, "/recover/start", {"email": "ghost@x.test", "phone": "+258840000000"})
    wrong_pair = post(c, "/recover/start", {"email": "u@x.test", "phone": "+258840000000"})
    assert unknown.status_code == wrong_pair.status_code == 200 and notify.SENT == []     # nothing sent, nothing revealed
    assert post(c, "/recover/start", {"email": "u@x.test", "phone": u.phone}).status_code == 200
    got = codes("u@x.test", u.phone)
    finish = {"email": "u@x.test", "phone": u.phone, "new_password": "brandnewpass1"}
    assert post(c, "/recover/finish", {**finish, "email_code": got["email"], "phone_code": "123456"}).status_code == 400
    assert post(c, "/recover/finish", {**finish, "email_code": got["email"], "phone_code": got["phone"]}).status_code == 200
    assert u.get("/me").json is None                                                      # old sessions ended
    assert post(app.test_client(), "/login", {"email": "u@x.test", "phone": u.phone, "password": "password123"}).status_code == 401
    assert post(app.test_client(), "/login", {"email": "u@x.test", "phone": u.phone, "password": "brandnewpass1"}).status_code == 200
    assert any("changed" in m["body"] for m in notify.SENT)                                # both channels told
    assert post(c, "/recover/finish", {**finish, "email_code": got["email"], "phone_code": got["phone"]}).status_code == 400   # codes work once


def test_codes_arrive_in_the_users_language(app):
    c = app.test_client()
    post(c, "/register", {**SIGNUP, "language": "pt"})
    assert any("Código" in m["body"] for m in notify.SENT)
    c2 = app.test_client()
    post(c2, "/register", {**SIGNUP, "email": "z@x.test", "phone": "+258842222222", "language": "ar"})
    assert any("رمز" in m["body"] for m in notify.SENT)


def test_resend_has_a_cooldown(app):
    c = app.test_client()
    post(c, "/register", SIGNUP)
    r = post(c, "/register/resend", {"email": "maria@x.test", "phone": "+258841234567", "channel": "email"})
    assert r.status_code == 429
