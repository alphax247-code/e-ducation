"""FastAPI application entrypoint for e-Ducation v7."""
import logging
import os
import sqlite3
import time
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from . import config, db, security, staffsec
from .core.context import set_config, set_request
from .errors import ApiError
from .routes import (
    announce, assessments, auth, chat, classroom, courses, forum, guardians,
    help, lessons, library, notifications, plans, privacy, recordings,
    school_records, schools, staff_board, staff_forum, staff_login,
    staff_manage, staff_rights, staff_schools, staff_support, staff_tech, wallet,
)

STATIC = os.path.join(os.path.dirname(__file__), "..", "static")
CSP = (
    "default-src 'self'; media-src 'self' blob:; img-src 'self' data: blob:; "
    "worker-src 'self' blob:; object-src 'none'; base-uri 'none'; frame-ancestors 'none'"
)


class ClassroomSignallingHub:
    """In-memory WebSocket signalling hub for v7 live classrooms."""

    def __init__(self):
        self.rooms: dict[str, dict[str, WebSocket]] = {}

    async def connect(self, room_id: str, peer_id: str, websocket: WebSocket):
        await websocket.accept()
        self.rooms.setdefault(room_id, {})[peer_id] = websocket

    def disconnect(self, room_id: str, peer_id: str):
        room = self.rooms.get(room_id)
        if not room:
            return
        room.pop(peer_id, None)
        if not room:
            self.rooms.pop(room_id, None)

    async def broadcast(self, room_id: str, sender_id: str, payload: dict):
        room = self.rooms.get(room_id, {})
        for peer_id, ws in list(room.items()):
            if peer_id != sender_id:
                await ws.send_json({"from": sender_id, **payload})


signalling_hub = ClassroomSignallingHub()


def create_fastapi_app(overrides: dict | None = None) -> FastAPI:
    cfg = config.load()
    if overrides:
        cfg.update(overrides)

    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        db.init(cfg["DATA_DIR"])
        yield

    app = FastAPI(
        title="e-Ducation",
        version="7.0.0-draft",
        lifespan=lifespan,
    )
    app.state.config = cfg
    set_config(cfg)

    @app.middleware("http")
    async def request_context_and_security(request: Request, call_next):
        set_request(request)
        try:
            security.check_csrf()
            security.load_user()
            staffsec.load()
            response = await call_next(request)
        except ApiError as exc:
            response = JSONResponse({"error": exc.message}, status_code=exc.status)
        finally:
            db.close()

        response.headers.setdefault("Content-Security-Policy", CSP)
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Referrer-Policy"] = "same-origin"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Permissions-Policy"] = "camera=(self), microphone=(self), geolocation=()"
        if request.url.scheme == "https" or request.headers.get("x-forwarded-proto") == "https":
            response.headers["Strict-Transport-Security"] = "max-age=31536000"
        return response

    @app.exception_handler(ApiError)
    async def api_error_handler(_request: Request, exc: ApiError):
        return JSONResponse({"error": exc.message}, status_code=exc.status)

    @app.exception_handler(sqlite3.IntegrityError)
    async def integrity_error_handler(_request: Request, _exc: sqlite3.IntegrityError):
        return JSONResponse({"error": "That has already been done."}, status_code=409)

    @app.exception_handler(Exception)
    async def unhandled_error_handler(request: Request, exc: Exception):
        logging.exception("unhandled error")
        try:
            conn = db.connect(cfg["DATA_DIR"])
            conn.execute(
                "INSERT INTO error_log(path,message,created_at) VALUES (?,?,?)",
                (request.url.path, f"{type(exc).__name__}: {exc}"[:500], int(time.time())),
            )
            conn.close()
        except Exception:
            pass
        return JSONResponse({"error": "Something went wrong on our side. It has been reported."}, status_code=500)

    for module in (
        auth, wallet, courses, lessons, plans, notifications, forum, announce, chat,
        staff_forum, classroom, recordings, assessments, library, help,
        staff_login, staff_manage, staff_support, staff_tech, staff_board,
        staff_rights, staff_schools, schools, school_records, guardians, privacy,
    ):
        app.include_router(module.bp.router, prefix="/api")

    @app.get("/api/health")
    async def health():
        return {"status": "ok", "version": "7.0.0-draft", "framework": "fastapi"}

    @app.websocket("/ws/classroom/{room_id}/{peer_id}")
    async def classroom_ws(websocket: WebSocket, room_id: str, peer_id: str):
        await signalling_hub.connect(room_id, peer_id, websocket)
        try:
            while True:
                data = await websocket.receive_json()
                await signalling_hub.broadcast(room_id, peer_id, data)
        except WebSocketDisconnect:
            signalling_hub.disconnect(room_id, peer_id)

    @app.get("/")
    async def index():
        return FileResponse(os.path.join(STATIC, "index.html"))

    @app.get("/staff")
    async def staff_page():
        return FileResponse(os.path.join(STATIC, "staff.html"))

    @app.get("/sw.js")
    async def service_worker():
        return FileResponse(
            os.path.join(STATIC, "sw.js"),
            media_type="text/javascript",
            headers={"Cache-Control": "no-cache"},
        )

    @app.get("/manifest.webmanifest")
    async def manifest():
        return FileResponse(
            os.path.join(STATIC, "manifest.webmanifest"),
            media_type="application/manifest+json",
        )

    if os.path.isdir(STATIC):
        app.mount("/static", StaticFiles(directory=STATIC), name="static")

    return app


app = create_fastapi_app()
