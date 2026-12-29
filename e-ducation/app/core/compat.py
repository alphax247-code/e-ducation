"""FastAPI compatibility layer for e-Ducation route modules."""
import inspect
import re
from functools import wraps
from typing import Any

from fastapi import APIRouter, Request, Response
from fastapi.responses import FileResponse, JSONResponse

from .context import current_app, g, get_request

_PATH_PARAM_RE = re.compile(r"<(?:(int|float|path|string):)?([a-zA-Z_][a-zA-Z0-9_]*)>")


def _convert_path(rule: str) -> str:
    def _repl(match):
        kind, name = match.group(1), match.group(2)
        if kind == "path":
            return f"{{{name}:path}}"
        return f"{{{name}}}"

    return _PATH_PARAM_RE.sub(_repl, rule)


def _param_types(rule: str) -> dict[str, type]:
    types: dict[str, type] = {}
    for match in _PATH_PARAM_RE.finditer(rule):
        kind, name = match.group(1), match.group(2)
        if kind == "int":
            types[name] = int
        elif kind == "float":
            types[name] = float
        else:
            types[name] = str
    return types


class Blueprint:
    """Drop-in replacement for Flask Blueprint backed by FastAPI APIRouter."""

    def __init__(self, name: str, _import_name: str, url_prefix: str = ""):
        self.name = name
        self.router = APIRouter(prefix=url_prefix)

    def _add_route(self, rule: str, methods: list[str], fn):
        fa_path = _convert_path(rule)
        ptypes = _param_types(rule)

        async def endpoint(request: Request):
            # Populate path params with proper types
            kwargs = {}
            for k, v in request.path_params.items():
                caster = ptypes.get(k, str)
                try:
                    kwargs[k] = caster(v)
                except (ValueError, TypeError):
                    return JSONResponse({"error": "Invalid path parameter."}, status_code=400)

            # Pre-read body for sync handlers that call request.get_json() / request.form / request.files
            body_bytes = await request.body()
            request.state._body_bytes = body_bytes
            if request.headers.get("content-type", "").startswith("multipart/form-data"):
                request.state._form = await request.form()
            else:
                request.state._form = None

            result = fn(**kwargs)
            if inspect.isawaitable(result):
                result = await result

            if isinstance(result, tuple) and len(result) == 2:
                body, status = result
                if isinstance(body, Response):
                    body.status_code = status
                    return body
                return JSONResponse(body, status_code=status)
            if isinstance(result, Response):
                return result
            return result

        endpoint.__name__ = fn.__name__
        self.router.add_api_route(fa_path, endpoint, methods=methods)
        return fn

    def route(self, rule: str, methods: list[str] | None = None):
        def decorator(fn):
            return self._add_route(rule, methods or ["GET"], fn)

        return decorator

    def get(self, rule: str):
        return self.route(rule, ["GET"])

    def post(self, rule: str):
        return self.route(rule, ["POST"])

    def put(self, rule: str):
        return self.route(rule, ["PUT"])

    def patch(self, rule: str):
        return self.route(rule, ["PATCH"])

    def delete(self, rule: str):
        return self.route(rule, ["DELETE"])


class _RequestProxy:
    """Proxy to the current FastAPI Request with Flask-compatible helpers."""

    def _req(self) -> Request:
        return get_request()

    @property
    def method(self) -> str:
        return self._req().method

    @property
    def path(self) -> str:
        return self._req().url.path

    @property
    def headers(self):
        return self._req().headers

    @property
    def cookies(self):
        return self._req().cookies

    @property
    def args(self):
        return self._req().query_params

    @property
    def remote_addr(self) -> str:
        client = self._req().client
        return client.host if client else "127.0.0.1"

    @property
    def is_secure(self) -> bool:
        return self._req().url.scheme == "https"

    @property
    def is_json(self) -> bool:
        ct = self._req().headers.get("content-type", "")
        return "application/json" in ct or "+json" in ct

    def get_json(self, silent: bool = False) -> Any:
        import json

        raw = getattr(self._req().state, "_body_bytes", b"")
        if not raw:
            return None if silent else {}
        try:
            return json.loads(raw)
        except Exception:
            if silent:
                return None
            raise

    def get_data(self, as_text: bool = False):
        raw = getattr(self._req().state, "_body_bytes", b"")
        return raw.decode("utf-8", errors="replace") if as_text else raw

    @property
    def form(self):
        return getattr(self._req().state, "_form", None) or {}

    @property
    def files(self):
        return getattr(self._req().state, "_form", None) or {}


request = _RequestProxy()


def jsonify(*args, **kwargs):
    if args and not kwargs:
        return JSONResponse(args[0])
    return JSONResponse(kwargs)


def send_file(path, mimetype=None, as_attachment=False, download_name=None):
    return FileResponse(
        path,
        media_type=mimetype,
        filename=download_name if as_attachment else None,
    )


def generate_password_hash(password: str) -> str:
    import hashlib
    import secrets

    salt = secrets.token_hex(16)
    dk = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt.encode("utf-8"), 260000)
    return f"pbkdf2:sha256:260000${salt}${dk.hex()}"


def check_password_hash(pwhash: str, password: str) -> bool:
    import hashlib
    import hmac

    try:
        method, salt, expected = pwhash.split("$", 2)
    except ValueError:
        return False
    if method.startswith("pbkdf2:sha256:"):
        iters = int(method.split(":")[2])
        dk = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt.encode("utf-8"), iters)
        return hmac.compare_digest(dk.hex(), expected)
    return False
