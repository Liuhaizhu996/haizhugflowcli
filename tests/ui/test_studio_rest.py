from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from fastapi.testclient import TestClient

from gflow_cli.config import get_settings, reset_settings
from gflow_cli.data.store import DataStore
from gflow_cli.ui.app import app
from gflow_cli.worker.queue import QueueRepository


@pytest.fixture
def client(monkeypatch: pytest.MonkeyPatch) -> Iterator[TestClient]:
    monkeypatch.setenv("GFLOW_GUI_ADMIN_PASSWORD", "correct horse battery")
    reset_settings()
    with patch("gflow_cli.ui.app.FlowWorker") as worker_cls:
        worker = MagicMock()
        worker.start = AsyncMock()
        worker.stop = MagicMock()
        worker.close = MagicMock()
        worker_cls.return_value = worker
        with TestClient(app) as test_client:
            yield test_client


def _login(client: TestClient) -> None:
    response = client.post(
        "/api/v1/auth/login",
        json={"password": "correct horse battery"},  # pragma: allowlist secret
    )
    assert response.status_code == 200
    assert response.json()["authenticated"] is True
    assert "HttpOnly" in response.headers["set-cookie"]
    assert "SameSite=strict" in response.headers["set-cookie"]


def test_spa_and_health_are_public_but_data_is_not(client: TestClient) -> None:
    home = client.get("/")
    assert home.status_code == 200
    assert "Haizhu GFlow Studio" in home.text
    assert "default-src 'self'" in home.headers["content-security-policy"]

    assert client.get("/healthz").json() == {"status": "ok"}
    assert client.get("/api/v1/dashboard").status_code == 401


def test_login_status_wrong_password_and_logout(client: TestClient) -> None:
    wrong = client.post("/api/v1/auth/login", json={"password": "wrong password value"})
    assert wrong.status_code == 401
    assert wrong.json()["detail"] == "管理员密码不正确"

    _login(client)
    assert client.get("/api/v1/auth/status").json()["authenticated"] is True

    logout = client.post("/api/v1/auth/logout")
    assert logout.status_code == 204
    assert client.get("/api/v1/auth/status").json()["authenticated"] is False


def test_cookie_tampering_is_rejected(client: TestClient) -> None:
    _login(client)
    cookie = client.cookies.get("gflow_studio_session")
    assert cookie
    client.cookies.set("gflow_studio_session", cookie + "tampered")

    assert client.get("/api/v1/dashboard").status_code == 401


def test_anonymous_and_cross_origin_generation_are_rejected(client: TestClient) -> None:
    payload = {"kind": "image", "prompt": "a lighthouse in rain", "aspect": "16:9"}
    assert client.post("/api/v1/generate", json=payload).status_code == 401

    _login(client)
    blocked = client.post(
        "/api/v1/generate",
        json=payload,
        headers={"Origin": "https://evil.example"},
    )
    assert blocked.status_code == 403


def test_generation_enqueues_and_tasks_can_be_listed_and_cancelled(client: TestClient) -> None:
    _login(client)
    response = client.post(
        "/api/v1/generate",
        json={
            "kind": "image",
            "prompt": "cinematic harbor at blue hour",
            "aspect": "16:9",
            "model": "nano2",
            "count": 2,
        },
    )
    assert response.status_code == 202
    task_id = response.json()["task_id"]
    assert response.json()["status"] == "pending"

    tasks = client.get("/api/v1/tasks")
    assert tasks.status_code == 200
    assert tasks.json()["total"] == 1
    assert tasks.json()["items"][0]["task_id"] == task_id
    assert tasks.json()["items"][0]["payload"]["prompt"].startswith("cinematic")

    cancelled = client.delete(f"/api/v1/tasks/{task_id}")
    assert cancelled.status_code == 200
    assert cancelled.json()["status"] == "failed"
    assert cancelled.json()["error"]["type"].endswith("/cancelled")


def test_invalid_generation_never_writes_a_queue_row(client: TestClient) -> None:
    _login(client)
    response = client.post(
        "/api/v1/generate",
        json={"kind": "video", "prompt": "", "aspect": "4:3", "count": 9},
    )
    assert response.status_code == 422

    with DataStore.open(get_settings().resolved_db_path()) as store:
        assert QueueRepository(store).count_tasks() == 0


def test_asset_library_and_file_stream(client: TestClient, tmp_path: Path) -> None:
    _login(client)
    db_path = get_settings().resolved_db_path()
    image_path = tmp_path / "示例 image.png"
    image_path.write_bytes(b"\x89PNG\r\n\x1a\nfixture")

    with DataStore.open(db_path) as store:
        store.conn.execute(
            "INSERT INTO profiles(name, profile_dir, first_seen_at, last_used_at) "
            "VALUES (?, ?, ?, ?)",
            ("default", str(tmp_path), "2026-07-14T00:00:00+00:00", "2026-07-14T00:00:00+00:00"),
        )
        store.conn.execute(
            "INSERT INTO projects(id, profile_name, flow_project_id, title, source, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            (
                "project-row",
                "default",
                "flow-project",
                "Demo",
                "studio",
                "2026-07-14T00:00:00+00:00",
            ),
        )
        store.conn.execute(
            "INSERT INTO assets(id, profile_name, flow_project_id, flow_media_id, kind, status, "
            "model, aspect_ratio, created_at, metadata_json) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                "asset-row",
                "default",
                "flow-project",
                "media-123",
                "image",
                "completed",
                "NARWHAL",
                "16:9",
                "2026-07-14T00:00:00+00:00",
                "{}",
            ),
        )
        store.conn.execute(
            "INSERT INTO local_files("
            "id, profile_name, asset_id, path, bytes, media_type, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?)",
            (
                "file-row",
                "default",
                "asset-row",
                str(image_path),
                image_path.stat().st_size,
                "image/png",
                "2026-07-14T00:00:00+00:00",
            ),
        )
        store.conn.commit()

    response = client.get("/api/v1/assets?kind=image")
    assert response.status_code == 200
    item = response.json()["items"][0]
    assert item["media_id"] == "media-123"
    assert item["file_url"] == "/api/v1/assets/media-123/file"
    assert "local_path" not in item

    file_response = client.get(item["file_url"])
    assert file_response.status_code == 200
    assert file_response.headers["content-type"] == "image/png"
    assert file_response.content.startswith(b"\x89PNG")


def test_dashboard_summarises_empty_catalog(client: TestClient) -> None:
    _login(client)
    response = client.get("/api/v1/dashboard")

    assert response.status_code == 200
    body = response.json()
    assert body["counts"] == {"images": 0, "videos": 0, "pending": 0, "processing": 0}
    assert body["active_profile"] == "default"
    assert body["recent_tasks"] == []
