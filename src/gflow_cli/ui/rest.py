from __future__ import annotations

import mimetypes
from pathlib import Path
from typing import Annotated, Literal
from urllib.parse import urlsplit
from uuid import uuid4

import structlog
from fastapi import APIRouter, Cookie, Depends, HTTPException, Query, Request, Response, status
from fastapi.responses import FileResponse

from gflow_cli.config import Settings, get_settings
from gflow_cli.data.queries import ImageRow, VideoRow, list_images, list_videos
from gflow_cli.data.redaction import redact_metadata
from gflow_cli.data.repository import DataRepository
from gflow_cli.data.store import DataStore
from gflow_cli.ui.auth import (
    SESSION_COOKIE_NAME,
    SessionManager,
    password_matches,
    validate_admin_password,
)
from gflow_cli.ui.schemas import (
    AssetOut,
    AssetPageOut,
    AuthOut,
    DashboardCounts,
    DashboardOut,
    EnqueueOut,
    GenerationIn,
    LoginIn,
    TaskOut,
    TaskPageOut,
)
from gflow_cli.worker.queue import QueueRepository, QueueTask

logger = structlog.get_logger()
router = APIRouter(prefix="/api/v1", tags=["studio"])


def _admin_password(settings: Settings) -> str:
    secret = settings.gui_admin_password
    if secret is None:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Studio 管理员密码尚未配置",
        )
    try:
        return validate_admin_password(secret.get_secret_value())
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Studio 管理员密码配置不安全",
        ) from exc


def _session_manager(settings: Settings) -> SessionManager:
    return SessionManager(_admin_password(settings), settings.gui_session_ttl_seconds)


def _validate_origin(request: Request) -> None:
    origin = request.headers.get("origin")
    if not origin:
        return
    parsed = urlsplit(origin)
    expected_host = request.headers.get("host", "").casefold()
    if parsed.scheme not in {"http", "https"} or parsed.netloc.casefold() != expected_host:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="跨站请求已拒绝")


def require_admin(
    request: Request,
    session: Annotated[str | None, Cookie(alias=SESSION_COOKIE_NAME)] = None,
) -> None:
    if not _session_manager(get_settings()).verify(session):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="请先登录")
    if request.method not in {"GET", "HEAD", "OPTIONS"}:
        _validate_origin(request)


Admin = Annotated[None, Depends(require_admin)]


def _task_out(task: QueueTask) -> TaskOut:
    payload = redact_metadata(task.payload)
    return TaskOut(
        task_id=task.task_id,
        profile_name=task.profile_name,
        task_type=task.task_type,
        payload=payload,
        status=task.status,
        flow_media_id=task.flow_media_id,
        error=redact_metadata(task.error) if task.error else None,
        created_at=task.created_at,
        updated_at=task.updated_at,
    )


def _asset_out(row: ImageRow | VideoRow, kind: Literal["image", "video"]) -> AssetOut:
    local_path = Path(row.local_path) if row.local_path else None
    return AssetOut(
        media_id=row.media_id,
        kind=kind,
        profile=row.profile,
        project_id=row.project_id,
        prompt=row.prompt,
        aspect=row.aspect,
        model=row.model,
        duration=row.duration if isinstance(row, VideoRow) else None,
        created_at=row.created_at.isoformat(),
        file_url=(
            f"/api/v1/assets/{row.media_id}/file"
            if local_path is not None and local_path.is_file()
            else None
        ),
    )


@router.post("/auth/login", response_model=AuthOut)
def login(payload: LoginIn, request: Request, response: Response) -> AuthOut:
    settings = get_settings()
    expected = _admin_password(settings)
    if not password_matches(payload.password, expected):
        logger.warning(
            "studio.login_failed", client=request.client.host if request.client else None
        )
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="管理员密码不正确")
    token = _session_manager(settings).issue()
    response.set_cookie(
        SESSION_COOKIE_NAME,
        token,
        max_age=settings.gui_session_ttl_seconds,
        httponly=True,
        secure=request.url.scheme == "https",
        samesite="strict",
        path="/",
    )
    logger.info("studio.login_succeeded", client=request.client.host if request.client else None)
    return AuthOut(authenticated=True, expires_in=settings.gui_session_ttl_seconds)


@router.get("/auth/status", response_model=AuthOut)
def auth_status(
    session: Annotated[str | None, Cookie(alias=SESSION_COOKIE_NAME)] = None,
) -> AuthOut:
    settings = get_settings()
    authenticated = _session_manager(settings).verify(session)
    return AuthOut(
        authenticated=authenticated,
        expires_in=settings.gui_session_ttl_seconds if authenticated else None,
    )


@router.post("/auth/logout", status_code=status.HTTP_204_NO_CONTENT)
def logout(request: Request, response: Response) -> None:
    _validate_origin(request)
    response.delete_cookie(SESSION_COOKIE_NAME, path="/", samesite="strict")


@router.get("/health")
def health(_: Admin) -> dict[str, object]:
    settings = get_settings()
    with DataStore.open(settings.resolved_db_path()) as store:
        store.conn.execute("SELECT 1").fetchone()
    return {"status": "ok", "profile": settings.profile or "default", "database": "ready"}


@router.post("/generate", response_model=EnqueueOut, status_code=status.HTTP_202_ACCEPTED)
def enqueue_generation(payload: GenerationIn, _: Admin) -> EnqueueOut:
    settings = get_settings()
    profile_name = payload.profile or settings.profile or "default"
    task_type = "t2i" if payload.kind == "image" else "t2v"
    task_payload: dict[str, object] = {
        "prompt": payload.prompt,
        "aspect": payload.aspect,
        "count": payload.count,
    }
    if payload.model:
        task_payload["model"] = payload.model
    if payload.seed is not None:
        task_payload["seed"] = payload.seed
    if payload.project_id:
        task_payload["project_id"] = payload.project_id
    if payload.kind == "video":
        task_payload["mode"] = "t2v"
        if payload.duration is not None:
            task_payload["duration"] = payload.duration

    task_id = f"studio-{uuid4().hex}"
    with DataStore.open(settings.resolved_db_path()) as store:
        DataRepository(store).upsert_profile(profile_name, settings.profile_subdir(profile_name))
        QueueRepository(store).enqueue_task(task_id, profile_name, task_type, task_payload)
    logger.info("studio.task_enqueued", task_id=task_id, task_type=task_type, profile=profile_name)
    return EnqueueOut(task_id=task_id, status="pending")


@router.get("/tasks", response_model=TaskPageOut)
def tasks(
    _: Admin,
    task_status: Annotated[
        Literal["pending", "processing", "completed", "failed"] | None,
        Query(alias="status"),
    ] = None,
    profile: str | None = None,
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
) -> TaskPageOut:
    settings = get_settings()
    with DataStore.open(settings.resolved_db_path()) as store:
        repo = QueueRepository(store)
        items = repo.list_tasks(
            status=task_status, profile_name=profile, limit=limit, offset=offset
        )
        total = repo.count_tasks(status=task_status, profile_name=profile)
    return TaskPageOut(
        items=[_task_out(item) for item in items], total=total, limit=limit, offset=offset
    )


@router.get("/tasks/{task_id}", response_model=TaskOut)
def task_detail(task_id: str, _: Admin) -> TaskOut:
    with DataStore.open(get_settings().resolved_db_path()) as store:
        task = QueueRepository(store).get_task(task_id)
    if task is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="任务不存在")
    return _task_out(task)


@router.delete("/tasks/{task_id}", response_model=TaskOut)
def cancel_task(task_id: str, _: Admin) -> TaskOut:
    with DataStore.open(get_settings().resolved_db_path()) as store:
        repo = QueueRepository(store)
        existing = repo.get_task(task_id)
        if existing is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="任务不存在")
        if not repo.cancel_pending_task(task_id):
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="只能取消等待中的任务")
        task = repo.get_task(task_id)
    if task is None:  # defensive: the row cannot disappear inside this transaction boundary
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="任务不存在")
    return _task_out(task)


@router.get("/assets", response_model=AssetPageOut)
def assets(
    _: Admin,
    kind: Literal["image", "video", "all"] = "all",
    profile: str | None = None,
    limit: int = Query(default=30, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
) -> AssetPageOut:
    db_path = get_settings().resolved_db_path()
    image_rows = (
        list_images(db_path=db_path, profile=profile, limit=limit, offset=offset)
        if kind in {"image", "all"}
        else []
    )
    video_rows = (
        list_videos(db_path=db_path, profile=profile, limit=limit, offset=offset)
        if kind in {"video", "all"}
        else []
    )
    combined = [_asset_out(row, "image") for row in image_rows]
    combined.extend(_asset_out(row, "video") for row in video_rows)
    combined.sort(key=lambda item: item.created_at, reverse=True)
    combined = combined[:limit]
    with DataStore.open(db_path) as store:
        if kind == "all":
            row = store.conn.execute(
                "SELECT COUNT(*) AS total FROM assets WHERE (? IS NULL OR profile_name = ?)",
                (profile, profile),
            ).fetchone()
        else:
            row = store.conn.execute(
                "SELECT COUNT(*) AS total FROM assets "
                "WHERE kind = ? AND (? IS NULL OR profile_name = ?)",
                (kind, profile, profile),
            ).fetchone()
    return AssetPageOut(items=combined, total=int(row["total"]), limit=limit, offset=offset)


@router.get("/assets/{media_id}/file")
def asset_file(media_id: str, _: Admin) -> FileResponse:
    settings = get_settings()
    with DataStore.open(settings.resolved_db_path()) as store:
        row = store.conn.execute(
            """
            SELECT lf.path, lf.media_type
            FROM local_files lf
            JOIN assets a ON a.id = lf.asset_id
            WHERE a.flow_media_id = ?
            ORDER BY lf.created_at DESC
            LIMIT 1
            """,
            (media_id,),
        ).fetchone()
    if row is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="本地媒体文件不存在")
    path = Path(str(row["path"]))
    if not path.is_file():
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="本地媒体文件不存在")
    media_type = str(
        row["media_type"] or mimetypes.guess_type(path.name)[0] or "application/octet-stream"
    )
    return FileResponse(path, media_type=media_type)


@router.get("/dashboard", response_model=DashboardOut)
def dashboard(_: Admin) -> DashboardOut:
    settings = get_settings()
    profile = settings.profile or "default"
    db_path = settings.resolved_db_path()
    with DataStore.open(db_path) as store:
        image_row = store.conn.execute(
            "SELECT COUNT(*) AS total FROM assets WHERE kind = 'image'"
        ).fetchone()
        video_row = store.conn.execute(
            "SELECT COUNT(*) AS total FROM assets WHERE kind = 'video'"
        ).fetchone()
        image_count = int(image_row["total"])
        video_count = int(video_row["total"])
        repo = QueueRepository(store)
        pending = repo.count_tasks(status="pending")
        processing = repo.count_tasks(status="processing")
        recent_tasks = repo.list_tasks(limit=5, offset=0)
    recent_images = list_images(db_path=db_path, profile=None, limit=4, offset=0)
    recent_videos = list_videos(db_path=db_path, profile=None, limit=4, offset=0)
    recent_assets = [_asset_out(row, "image") for row in recent_images]
    recent_assets.extend(_asset_out(row, "video") for row in recent_videos)
    recent_assets.sort(key=lambda item: item.created_at, reverse=True)
    return DashboardOut(
        counts=DashboardCounts(
            images=image_count, videos=video_count, pending=pending, processing=processing
        ),
        active_profile=profile,
        recent_tasks=[_task_out(item) for item in recent_tasks],
        recent_assets=recent_assets[:6],
    )
