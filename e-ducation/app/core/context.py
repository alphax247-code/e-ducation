"""Request-scoped contextvars for FastAPI (replaces Flask g, request, current_app)."""
from contextvars import ContextVar
from typing import Any

_db_var: ContextVar[Any] = ContextVar("db", default=None)
_user_var: ContextVar[Any] = ContextVar("user", default=None)
_staff_var: ContextVar[Any] = ContextVar("staff", default=None)
_staff_verified_var: ContextVar[bool] = ContextVar("staff_verified", default=False)
_request_var: ContextVar[Any] = ContextVar("request", default=None)
_config_var: ContextVar[dict] = ContextVar("config", default={})


class _GProxy:
    @property
    def db(self):
        return _db_var.get()

    @db.setter
    def db(self, value):
        _db_var.set(value)

    @property
    def user(self):
        return _user_var.get()

    @user.setter
    def user(self, value):
        _user_var.set(value)

    @property
    def staff(self):
        return _staff_var.get()

    @staff.setter
    def staff(self, value):
        _staff_var.set(value)

    @property
    def staff_verified(self):
        return _staff_verified_var.get()

    @staff_verified.setter
    def staff_verified(self, value):
        _staff_verified_var.set(value)

    def get(self, key: str, default=None):
        return getattr(self, key, default)

    def pop(self, key: str, default=None):
        val = getattr(self, key, default)
        if hasattr(self, key):
            setattr(self, key, None)
        return val

    def __contains__(self, key: str) -> bool:
        return getattr(self, key, None) is not None


class _AppProxy:
    @property
    def config(self) -> dict:
        return _config_var.get()


g = _GProxy()
current_app = _AppProxy()


def set_config(cfg: dict):
    _config_var.set(cfg)


def set_request(req):
    _request_var.set(req)


def get_request():
    return _request_var.get()
