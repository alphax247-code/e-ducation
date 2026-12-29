"""Vodacom M-Pesa Mozambique (Open API): customer-to-business collection and business-to-customer payouts.

Written from Vodacom's public Open API description (single-stage C2B, B2C and transaction-status calls). It is tested here only against a
local imitation of that API, NOT against Vodacom's sandbox: before going live, run it against the sandbox with your own credentials and
compare every field name with the current developer portal. The authorisation header is the API key encrypted (RSA, PKCS#1 v1.5)
with the public key Vodacom gives you, then base64 encoded; the encryption is done here in plain Python so no extra package is needed.

Settings: MPESA_BASE_URL, MPESA_API_KEY, MPESA_PUBLIC_KEY (base64 of the DER key), MPESA_SERVICE_PROVIDER_CODE, MPESA_ORIGIN.
The single-stage call waits while the customer approves on their phone, so the request can take up to MPESA_TIMEOUT seconds."""
import base64
import json
import os
import socket
import urllib.error
import urllib.parse
import urllib.request

from ..core.compat import current_app

from .base import Provider, ProviderError

SUCCESS = {"INS-0"}
STILL_OPEN = {"INS-9", "INS-10", "INS-1"}      # timeout, duplicate, internal error: ask again before deciding anything
DONE = {"completed", "success", "successful"}
LOST = {"cancelled", "canceled", "failed", "expired", "rejected"}


def _tlv(data, i):
    """One ASN.1 element: (tag, start of content, end of content)."""
    tag, length = data[i], data[i + 1]
    i += 2
    if length & 0x80:
        n = length & 0x7F
        length = int.from_bytes(data[i:i + n], "big")
        i += n
    return tag, i, i + length


def rsa_parts(public_key_b64):
    """Modulus and exponent from a base64 SubjectPublicKeyInfo (the form Vodacom publishes)."""
    der = base64.b64decode("".join(public_key_b64.split()))
    _, s, _ = _tlv(der, 0)                                   # SEQUENCE
    _, _, e = _tlv(der, s)                                   # AlgorithmIdentifier
    _, bs, be = _tlv(der, e)                                 # BIT STRING
    inner = der[bs + 1:be]                                   # skip the unused-bits byte
    _, s2, _ = _tlv(inner, 0)
    _, a, b = _tlv(inner, s2)
    n = int.from_bytes(inner[a:b], "big")
    _, c, d = _tlv(inner, b)
    return n, int.from_bytes(inner[c:d], "big")


def encrypt_key(api_key, public_key_b64):
    n, e = rsa_parts(public_key_b64)
    size = (n.bit_length() + 7) // 8
    message = api_key.encode()
    if len(message) > size - 11:
        raise ProviderError("The M-Pesa API key is too long for the public key.")
    pad = b""
    while len(pad) < size - 3 - len(message):                # random non-zero padding, as PKCS#1 v1.5 requires
        pad += bytes(x for x in os.urandom(size) if x)[:size - 3 - len(message) - len(pad)]
    block = b"\x00\x02" + pad + b"\x00" + message
    return base64.b64encode(pow(int.from_bytes(block, "big"), e, n).to_bytes(size, "big")).decode()


def _msisdn(raw):
    digits = "".join(c for c in (raw or "") if c.isdigit())
    return digits if digits.startswith("258") else "258" + digits.lstrip("0")


class MPesa(Provider):
    name = "mpesa"
    pushes = True
    payouts = True

    def _request(self, method, path, payload=None, query=None):
        cfg = current_app.config
        for k in ("MPESA_BASE_URL", "MPESA_API_KEY", "MPESA_PUBLIC_KEY", "MPESA_SERVICE_PROVIDER_CODE"):
            if not cfg[k]:
                raise ProviderError("M-Pesa is not configured.")
        url = cfg["MPESA_BASE_URL"].rstrip("/") + path + (("?" + urllib.parse.urlencode(query)) if query else "")
        req = urllib.request.Request(url, method=method, data=json.dumps(payload).encode() if payload is not None else None, headers={
            "Content-Type": "application/json", "Origin": cfg["MPESA_ORIGIN"],
            "Authorization": "Bearer " + encrypt_key(cfg["MPESA_API_KEY"], cfg["MPESA_PUBLIC_KEY"])})
        try:
            with urllib.request.urlopen(req, timeout=cfg["MPESA_TIMEOUT"]) as resp:
                return json.loads(resp.read() or b"{}")
        except urllib.error.HTTPError as exc:                # M-Pesa reports declines with a 4xx and a JSON body
            raw = exc.read()
            try:
                return json.loads(raw)
            except ValueError:
                raise ProviderError(f"M-Pesa answered {exc.code}.") from exc
        except (socket.timeout, TimeoutError):
            return {"output_ResponseCode": "INS-9", "output_ResponseDesc": "No answer in time"}
        except (urllib.error.URLError, OSError, ValueError) as exc:
            if isinstance(getattr(exc, "reason", None), (socket.timeout, TimeoutError)):
                return {"output_ResponseCode": "INS-9", "output_ResponseDesc": "No answer in time"}
            raise ProviderError(f"M-Pesa unreachable: {exc}") from exc

    def _money(self, path, reference, cents, msisdn):
        cfg = current_app.config
        out = self._request("POST", path, {
            "input_TransactionReference": reference.replace("-", "")[:20], "input_CustomerMSISDN": _msisdn(msisdn),
            "input_Amount": f"{cents / 100:.2f}", "input_ThirdPartyReference": reference[:30],
            "input_ServiceProviderCode": cfg["MPESA_SERVICE_PROVIDER_CODE"]})
        code = str(out.get("output_ResponseCode", ""))
        note = str(out.get("output_ResponseDesc", ""))[:150]
        ext = str(out.get("output_TransactionID") or out.get("output_ConversationID") or reference)
        return ("done" if code in SUCCESS else "open" if code in STILL_OPEN else "lost"), ext, note

    def _status(self, reference):
        cfg = current_app.config
        out = self._request("GET", "/ipg/v1x/queryTransactionStatus/", query={
            "input_QueryReference": reference[:30], "input_ServiceProviderCode": cfg["MPESA_SERVICE_PROVIDER_CODE"],
            "input_ThirdPartyReference": "Q" + reference.replace("-", "")[-12:]})
        word = str(out.get("output_ResponseTransactionStatus", "")).lower()
        if str(out.get("output_ResponseCode")) in SUCCESS and word in DONE:
            return "done"
        return "lost" if word in LOST else "open"

    def start_charge(self, payment, msisdn):
        state, ext, note = self._money("/ipg/v1x/c2bPayment/singleStage/", payment["reference"], payment["mzn_cents"], msisdn)
        return {"status": {"done": "confirmed", "open": "pending", "lost": "failed"}[state], "external_id": ext, "note": note}

    def check_charge(self, payment):
        return {"done": "confirmed", "open": "pending", "lost": "failed"}[self._status(payment["reference"])]

    def send_payout(self, payout, msisdn):
        state, ext, note = self._money("/ipg/v1x/b2cPayment/", f"PAYOUT-{payout['id']}", payout["mzn_cents"], msisdn)
        return {"status": {"done": "paid", "open": "processing", "lost": "failed"}[state], "external_id": ext}

    def check_payout(self, payout):
        return {"done": "paid", "open": "processing", "lost": "failed"}[self._status(f"PAYOUT-{payout['id']}")]
