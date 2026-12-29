"""Payment providers. Each one answers the same four questions, so the school code never knows who moves the money:
start a charge, read a webhook, check a charge's status, send a payout."""
from ..core.compat import current_app

from .base import Event, Provider, ProviderError
from .http import HttpGateway
from .manual import Manual
from .mpesa import MPesa
from .sandbox import Sandbox


def provider():
    mode = current_app.config["PAYMENTS_MODE"]
    if mode == "sandbox":
        return Sandbox()
    if mode == "gateway":
        return HttpGateway()
    if mode == "mpesa":
        return MPesa()
    return Manual()


def by_name(name):
    return {"sandbox": Sandbox, "gateway": HttpGateway, "mpesa": MPesa, "manual": Manual}.get(name, Manual)()
