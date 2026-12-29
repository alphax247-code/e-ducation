import base64
import json
import shutil
import subprocess
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from urllib.parse import parse_qs, urlparse

import pytest

from app import create_app
from app.gateway import mpesa
from conftest import Staff, User
from test_money_v4 import bal, db, give, one_row
from app.services import ledger

pytestmark = pytest.mark.skipif(not shutil.which("openssl"), reason="openssl is needed to make a test key")


@pytest.fixture(scope="module")
def keys(tmp_path_factory):
    d = tmp_path_factory.mktemp("keys")
    subprocess.run(["openssl", "genrsa", "-out", str(d / "k.pem"), "2048"], check=True, capture_output=True)
    pub = subprocess.run(["openssl", "rsa", "-in", str(d / "k.pem"), "-pubout", "-outform", "DER"], check=True, capture_output=True).stdout
    return d / "k.pem", base64.b64encode(pub).decode()


def decrypt(pem, token):
    out = subprocess.run(["openssl", "pkeyutl", "-decrypt", "-inkey", str(pem), "-pkeyopt", "rsa_padding_mode:pkcs1"],
                         input=base64.b64decode(token), check=True, capture_output=True)
    return out.stdout.decode()


def test_key_encryption_round_trips_with_openssl(keys):
    pem, pub = keys
    t1, t2 = mpesa.encrypt_key("my-secret-api-key", pub), mpesa.encrypt_key("my-secret-api-key", pub)
    assert decrypt(pem, t1) == "my-secret-api-key" and t1 != t2          # random padding: never the same twice


@pytest.fixture
def fake(keys):
    """A local imitation of the M-Pesa Open API. Numbers ending 9 are declined, ending 8 never answer."""
    pem, _ = keys
    seen, state = [], {"status": "Completed"}

    class H(BaseHTTPRequestHandler):
        def log_message(self, *a): pass

        def _send(self, code, body):
            raw = json.dumps(body).encode()
            self.send_response(code); self.send_header("Content-Type", "application/json"); self.send_header("Content-Length", str(len(raw))); self.end_headers()
            self.wfile.write(raw)

        def _auth(self):
            return decrypt(pem, self.headers["Authorization"].split()[1]) == "API-KEY-1" and self.headers["Origin"] == "developer.mpesa.vm.co.mz"

        def do_POST(self):
            body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            seen.append((self.path, body, self._auth()))
            if not self._auth():
                return self._send(401, {"output_ResponseCode": "INS-2", "output_ResponseDesc": "Invalid API Key"})
            if body["input_CustomerMSISDN"].endswith("9"):
                return self._send(422, {"output_ResponseCode": "INS-2006", "output_ResponseDesc": "Insufficient balance"})
            if body["input_CustomerMSISDN"].endswith("8"):
                return self._send(200, {"output_ResponseCode": "INS-9", "output_ResponseDesc": "Timeout"})
            self._send(201, {"output_ResponseCode": "INS-0", "output_ResponseDesc": "Request processed successfully", "output_TransactionID": "TX" + str(len(seen))})

        def do_GET(self):
            q = parse_qs(urlparse(self.path).query)
            seen.append((urlparse(self.path).path, q, self._auth()))
            self._send(200, {"output_ResponseCode": "INS-0", "output_ResponseTransactionStatus": state["status"]})

    srv = HTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{srv.server_port}", seen, state
    srv.shutdown()


@pytest.fixture
def mp(tmp_path, keys, fake):
    url, seen, state = fake
    from app import notify, security
    notify.SENT.clear(); security._failures.clear()
    app = create_app({"DATA_DIR": str(tmp_path), "PAYMENTS_MODE": "mpesa", "MPESA_BASE_URL": url, "MPESA_API_KEY": "API-KEY-1", "MPESA_PUBLIC_KEY": keys[1],
                      "MPESA_SERVICE_PROVIDER_CODE": "171717", "MPESA_TIMEOUT": 2, "RUN_JOBS": False, "TESTING": True, "STAFF_2FA": False, "NOTIFY_CAPTURE": True})
    app.seen, app.state = seen, state
    return app


def test_charge_confirms_credits_and_sends_expected_fields(mp):
    u = User(mp, "u@x.test", "Ursula")
    r = u.post("/payments", {"purpose": "credits", "credits": 10, "msisdn": "+258841234567"})
    assert r.status_code == 201 and r.json["status"] == "confirmed"
    assert u.me()["wallet"] == 1000
    path, body, ok = mp.seen[0]
    assert path == "/ipg/v1x/c2bPayment/singleStage/" and ok
    assert body["input_CustomerMSISDN"] == "258841234567" and body["input_ServiceProviderCode"] == "171717"
    assert body["input_Amount"] == f"{ledger_cost(mp, 1000) / 100:.2f}"


def ledger_cost(app, credits_cents):
    with app.app_context():
        return ledger.credits_to_mzn(credits_cents)


def test_declined_and_silent_charges(mp):
    u = User(mp, "u@x.test", "Ursula")
    r = u.post("/payments", {"purpose": "credits", "credits": 10, "msisdn": "+258841234569"})
    assert r.json["status"] == "failed" and u.me()["wallet"] == 0
    r = u.post("/payments", {"purpose": "credits", "credits": 10, "msisdn": "+258841234568"})       # no answer: stays open, never guessed
    assert r.json["status"] == "pending" and u.me()["wallet"] == 0
    db(mp, "UPDATE payments SET created_at=created_at-200, updated_at=updated_at-200 WHERE status='pending'")
    with mp.app_context():
        from app.services import payments
        payments.reconcile()                                  # the status call says Completed: now it is confirmed, once
        payments.reconcile()
    assert u.me()["wallet"] == 1000


def test_payout_through_mpesa(mp):
    t, m = User(mp, "t@x.test", "Teresa"), Staff(mp, "m@x.test", "Marta", "management")
    give(mp, t.id, 5000)
    pid = t.post("/payouts", {"credits": 30, "destination": t.phone}).json["id"]
    assert m.post(f"/staff/finance/payouts/{pid}", {"decision": "approve"}).status_code == 200
    assert one_row(mp, "SELECT status FROM payouts WHERE id=?", pid)["status"] == "paid"
    assert any(p == "/ipg/v1x/b2cPayment/" for p, *_ in mp.seen)
    assert bal(mp, ledger.payout(t.id)) == 0


def test_wrong_key_is_refused_and_nothing_is_credited(mp):
    mp.config["MPESA_API_KEY"] = "WRONG"
    u = User(mp, "u@x.test", "Ursula")
    r = u.post("/payments", {"purpose": "credits", "credits": 10, "msisdn": "+258841234567"})
    assert r.json["status"] == "failed" and u.me()["wallet"] == 0
