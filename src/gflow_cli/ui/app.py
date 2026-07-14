from __future__ import annotations

import asyncio
import contextlib
import json
import secrets
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

import structlog
from fastapi import FastAPI, Request, Response
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from gflow_cli.config import get_settings
from gflow_cli.data.redaction import redact_metadata
from gflow_cli.data.store import DataStore
from gflow_cli.mcp.server import server
from gflow_cli.ui.auth import validate_admin_password
from gflow_cli.ui.rest import router as rest_router
from gflow_cli.worker.daemon import FlowWorker
from gflow_cli.worker.queue import QueueRepository

logger = structlog.get_logger()


@asynccontextmanager
async def lifespan(app: FastAPI):
    # Startup
    settings = get_settings()
    secret = settings.gui_admin_password
    try:
        validate_admin_password(secret.get_secret_value() if secret else None)
    except ValueError as exc:
        msg = (
            "GFlow Studio requires GFLOW_GUI_ADMIN_PASSWORD with at least 12 non-default characters"
        )
        raise RuntimeError(msg) from exc
    profile_name = settings.profile or "default"
    db_path = settings.resolved_db_path()

    logger.info(
        "Initializing gflow-daemon lifespan", profile_name=profile_name, db_path=str(db_path)
    )

    # 1. Database sweep: clear processing tasks
    with DataStore.open(db_path) as store:
        repo = QueueRepository(store)
        swept_count = repo.fail_processing_tasks(
            profile_name, "Daemon shut down or restarted unexpectedly."
        )
        if swept_count > 0:
            logger.info("Swept hung processing tasks to failed on startup", count=swept_count)

    # Write daemon lockfile
    import os

    profile_dir = settings.profile_subdir(profile_name)
    profile_dir.mkdir(parents=True, exist_ok=True)
    daemon_lock = profile_dir / "profile.lock"
    daemon_lock.write_text(str(os.getpid()))

    # 2. Start FlowWorker loop in background
    worker = FlowWorker(profile_name, str(db_path))
    worker_task = asyncio.create_task(worker.start())
    app.state.worker = worker
    app.state.worker_task = worker_task

    yield

    # Shutdown
    logger.info("Shutting down gflow-daemon lifespan")
    daemon_lock = settings.profile_subdir(profile_name) / "profile.lock"
    if daemon_lock.exists():
        with contextlib.suppress(FileNotFoundError):
            daemon_lock.unlink()

    worker.stop()
    worker_task.cancel()
    # Await the worker's completion. gather(..., return_exceptions=True) captures
    # the worker task's own CancelledError as a result instead of swallowing a
    # genuine cancellation of this lifespan task, which is re-raised.
    await asyncio.gather(worker_task, return_exceptions=True)
    worker.close()
    logger.info("gflow-daemon worker stopped cleanly")


app = FastAPI(
    title="Haizhu GFlow Studio",
    version="1.0",
    lifespan=lifespan,
    docs_url=None,
    redoc_url=None,
    openapi_url=None,
)
app.include_router(rest_router)

_STATIC_DIR = Path(__file__).with_name("static")


@app.get("/", include_in_schema=False)
async def studio_index() -> FileResponse:
    return FileResponse(_STATIC_DIR / "index.html", media_type="text/html")


@app.get("/healthz", include_in_schema=False)
async def healthz() -> dict[str, str]:
    """Non-sensitive liveness endpoint used by container orchestrators."""
    return {"status": "ok"}


app.mount("/static", StaticFiles(directory=_STATIC_DIR), name="studio-static")

mcp_sse_app = server.sse_app(mount_path="/mcp")


class LogMcpRequestsMiddleware:
    def __init__(self, app: ASGIApp):
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        path = scope.get("path", "")
        if path.startswith("/mcp"):
            if path in ("/mcp/message", "/mcp/messages"):
                try:
                    # Read all body chunks safely
                    body_bytes = b""
                    more_body = True
                    chunks: list[bytes] = []
                    while more_body:
                        message = await receive()
                        chunks.append(message.get("body", b""))
                        more_body = message.get("more_body", False)
                    body_bytes = b"".join(chunks)

                    if body_bytes:
                        try:
                            body_json = json.loads(body_bytes)
                            redacted = redact_metadata(body_json)
                            logger.info("Incoming MCP request payload", path=path, payload=redacted)
                        except Exception:
                            logger.info(
                                "Incoming MCP request raw payload", path=path, size=len(body_bytes)
                            )

                    # Reconstruct receive so downstream handlers can read it
                    async def wrapped_receive() -> dict[str, Any]:
                        return {"type": "http.request", "body": body_bytes, "more_body": False}

                    await self.app(scope, wrapped_receive, send)
                    return
                except Exception as exc:
                    logger.warning("Failed to parse request body in middleware", exc_info=exc)
            else:
                logger.info("Incoming MCP request", path=path)

        await self.app(scope, receive, send)


app.add_middleware(LogMcpRequestsMiddleware)


class McpTokenMiddleware:
    """Require the daemon bearer token when one is configured."""

    def __init__(self, app: ASGIApp):
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        path = str(scope.get("path", ""))
        if scope["type"] == "http" and path.startswith("/mcp"):
            expected = get_settings().daemon_token
            if expected:
                headers = {
                    key.decode("latin-1").casefold(): value.decode("latin-1")
                    for key, value in scope.get("headers", [])
                }
                supplied = headers.get("authorization", "")
                valid = supplied.startswith("Bearer ") and secrets.compare_digest(
                    supplied[7:], expected
                )
                if not valid:
                    response = JSONResponse(
                        {"detail": "A valid daemon bearer token is required"}, status_code=401
                    )
                    await response(scope, receive, send)
                    return
        await self.app(scope, receive, send)


class SecurityHeadersMiddleware:
    """Apply a strict offline-first browser security policy."""

    _HEADERS = (
        (
            b"content-security-policy",
            b"default-src 'self'; img-src 'self' data: blob:; media-src 'self' blob:; "
            b"object-src 'none'; frame-ancestors 'none'; base-uri 'self'; form-action 'self'",
        ),
        (b"x-content-type-options", b"nosniff"),
        (b"x-frame-options", b"DENY"),
        (b"referrer-policy", b"no-referrer"),
        (b"permissions-policy", b"camera=(), microphone=(), geolocation=()"),
    )

    def __init__(self, app: ASGIApp):
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        async def security_send(message: Message) -> None:
            if message["type"] == "http.response.start":
                headers = list(message.get("headers", []))
                headers.extend(self._HEADERS)
                message["headers"] = headers
            await send(message)

        await self.app(scope, receive, security_send)


app.add_middleware(McpTokenMiddleware)
app.add_middleware(SecurityHeadersMiddleware)


class AlreadySentResponse(Response):
    """Response that does nothing; used when response was already written to ASGI send."""

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        pass


@app.post("/mcp/message")
async def post_mcp_message_singular(request: Request) -> Response:
    """Route singular message requests to the mounted Starlette app messages path."""
    scope = dict(request.scope)
    scope["path"] = "/messages"
    scope["raw_path"] = b"/messages"
    receive = request._receive  # type: ignore[reportPrivateUsage]
    send = request._send  # type: ignore[reportPrivateUsage]
    await mcp_sse_app(scope, receive, send)
    return AlreadySentResponse()


# Mount Starlette SSE application after defining more specific routes
app.mount("/mcp", mcp_sse_app)
