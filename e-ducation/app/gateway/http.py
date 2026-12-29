"""A generic JSON gateway. Point GATEWAY_URL at an aggregator, or at a small adapter you run in front of a mobile-money API
(M-Pesa, e-Mola, an aggregator). The contract this school speaks is in README.md ("Payment gateway contract").
All requests are signed with the key as a Bearer token; webhooks are signed with HMAC-SHA256 of the raw body."""
import hashlib
import hmac
import json
import urllib.error
import urllib.request

from ..core.compat import current_app

from .base import Event, Provider, ProviderError

TIMEOUT = 15


class HttpGateway(Provider):
    name = "gateway"
    pushes = True

    @property
    def payouts(self):
        return bool(current_app.config["GATEWAY_PAYOUTS"])

    def _call(self, method, path, payload=None):
        cfg = current_app.config
        if not cfg["GATEWAY_URL"] or not cfg["GATEWAY_KEY"]:
            raise ProviderError("The payment gateway is not configured.")
        data = json.dumps(payload).encode() if payload is not None else None
        req = urllib.request.Request(cfg["GATEWAY_URL"].rstrip("/") + path, data=data, method=method,
                                     headers={"Authorization": "Bearer " + cfg["GATEWAY_KEY"], "Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=TIMEOUT) as resp:
                return json.loads(resp.read() or b"{}")
        except urllib.error.HTTPError as exc:
            detail = exc.read()[:300].decode("utf-8", "replace")
            raise ProviderError(f"Gateway answered {exc.code}: {detail}") from exc
        except (urllib.error.URLError, TimeoutError, json.JSONDecodeError, OSError) as exc:
            raise ProviderError(f"Gateway unreachable or unreadable: {exc}") from exc

    def start_charge(self, payment, msisdn):
        cfg = current_app.config
        out = self._call("POST", "/charges", {
            "reference": payment["reference"], "amount_mzn_cents": payment["mzn_cents"], "currency": "MZN", "msisdn": msisdn,
            "description": "e-Ducation credits" if payment["purpose"] == "credits" else "e-Ducation teacher subscription",
            "callback_url": (cfg["PUBLIC_URL"].rstrip("/") + "/api/webhooks/gateway") if cfg["PUBLIC_URL"] else ""})
        status = {"succeeded": "confirmed", "pending": "pending", "failed": "failed"}.get(out.get("status"))
        if not status or not out.get("id"):
            raise ProviderError("The gateway answered with an unknown status.")
        return {"status": status, "external_id": str(out["id"]), "note": out.get("message", "")}

    def check_charge(self, payment):
        out = self._call("GET", "/charges/" + str(payment["external_id"]))
        return {"succeeded": "confirmed", "pending": "pending", "failed": "failed"}.get(out.get("status"), "pending")

    def parse_webhook(self, headers, raw):
        secret = current_app.config["GATEWAY_WEBHOOK_SECRET"]
        if not secret:
            raise ProviderError("Webhook secret is not configured.")
        sent = headers.get("X-Signature", "")
        if not hmac.compare_digest(sent, hmac.new(secret.encode(), raw, hashlib.sha256).hexdigest()):
            raise ProviderError("Bad signature.")
        try:
            body = json.loads(raw)
            events = body["events"] if "events" in body else [body]
            return [Event(id=str(e["event_id"]), kind=e["type"], reference=str(e["reference"]),
                          amount_mzn_cents=int(e.get("amount_mzn_cents") or 0), reason=str(e.get("reason", ""))[:200]) for e in events]
        except (ValueError, KeyError, TypeError) as exc:
            raise ProviderError("Unreadable webhook body.") from exc

    def send_payout(self, payout, msisdn):
        out = self._call("POST", "/payouts", {"reference": f"PAYOUT-{payout['id']}", "amount_mzn_cents": payout["mzn_cents"],
                                              "currency": "MZN", "msisdn": msisdn})
        status = {"succeeded": "paid", "pending": "processing", "failed": "failed"}.get(out.get("status"))
        if not status or not out.get("id"):
            raise ProviderError("The gateway answered with an unknown status.")
        return {"status": status, "external_id": str(out["id"])}

    def check_payout(self, payout):
        out = self._call("GET", "/payouts/" + str(payout["external_id"]))
        return {"succeeded": "paid", "pending": "processing", "failed": "failed"}.get(out.get("status"), "processing")
