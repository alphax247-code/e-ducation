from .base import Provider


class Manual(Provider):
    """The customer pays outside the app (mobile money to the school's number) and types the transaction ID.
    A staff member checks the school's statement and confirms. Payouts are also paid by hand."""
    name = "manual"

    def start_charge(self, payment, msisdn):
        return {"status": "pending", "external_id": payment["reference"], "note": "Waiting for staff to confirm"}

    def check_charge(self, payment):
        return "pending"
