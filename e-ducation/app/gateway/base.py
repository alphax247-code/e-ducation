from dataclasses import dataclass


class ProviderError(Exception):
    """The provider refused, timed out or answered nonsense. Money has not moved."""


@dataclass
class Event:
    id: str            # unique per event; repeats are ignored
    kind: str          # charge.succeeded | charge.failed | payout.succeeded | payout.failed
    reference: str     # our reference for the payment or payout
    amount_mzn_cents: int = 0
    reason: str = ""


class Provider:
    name = "base"
    pushes = False       # True: the provider asks the customer's phone to approve (no transaction ID typed by hand)
    payouts = False      # True: the provider can send withdrawals

    def start_charge(self, payment, msisdn):
        """Returns {'status': 'pending'|'confirmed'|'failed', 'external_id': str, 'note': str}."""
        raise NotImplementedError

    def check_charge(self, payment):
        """Returns 'pending' | 'confirmed' | 'failed'."""
        raise NotImplementedError

    def parse_webhook(self, headers, raw):
        """Verify the signature and return a list of Event. Raise ProviderError when the call is not genuine."""
        raise ProviderError("This provider sends no webhooks.")

    def send_payout(self, payout, msisdn):
        raise ProviderError("This provider cannot send payouts.")

    def check_payout(self, payout):
        raise ProviderError("This provider cannot send payouts.")
