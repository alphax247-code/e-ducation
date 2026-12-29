import secrets

from .base import Provider


class Sandbox(Provider):
    """Test mode: charges succeed at once and no money moves."""
    name = "sandbox"
    pushes = True
    payouts = True

    def start_charge(self, payment, msisdn):
        return {"status": "confirmed", "external_id": "SBX-" + secrets.token_hex(5), "note": "Test mode"}

    def check_charge(self, payment):
        return "confirmed"

    def send_payout(self, payout, msisdn):
        return {"status": "paid", "external_id": "SBX-" + secrets.token_hex(5)}

    def check_payout(self, payout):
        return "paid"
