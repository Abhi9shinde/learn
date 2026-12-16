import json

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import create_async_engine

from assistant.api.app import create_app
from assistant.config import Settings
from assistant.db.base import Base


@pytest_asyncio.fixture
async def api_app(tmp_path):
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    async with engine.begin() as connection:
        await connection.run_sync(Base.metadata.create_all)

    workspace = tmp_path / "workspace"
    workspace.mkdir()
    settings = Settings.from_sources(
        environ={},
        overrides={
            "data_dir": tmp_path,
            "api_token": "test-token",
            "permitted_folders": [workspace],
            "max_request_bytes": 65536,
            "rate_limit_requests": 100,
        },
    )
    app = create_app(settings=settings, engine=engine)
    yield app
    await engine.dispose()


@pytest_asyncio.fixture
async def client(api_app):
    transport = ASGITransport(app=api_app)
    async with AsyncClient(
        transport=transport,
        base_url="http://test",
    ) as http:
        yield http


@pytest.mark.asyncio
async def test_health_and_authentication(client):
    health = await client.get("/api/v1/health")
    assert health.status_code == 200
    assert health.json()["api_version"] == "v1"

    missing = await client.get("/api/v1/tasks")
    assert missing.status_code == 401
    assert missing.json()["error"]["code"] == "authentication_required"

    invalid = await client.get(
        "/api/v1/tasks",
        headers={"Authorization": "Bearer wrong"},
    )
    assert invalid.status_code == 401


@pytest.mark.asyncio
async def test_task_api_crud_stale_conflict_and_validation(client):
    headers = {"Authorization": "Bearer test-token"}

    created = await client.post(
        "/api/v1/tasks",
        headers=headers,
        json={
            "title": "API task",
            "description": "Created through FastAPI",
            "due_at": "2026-12-20T10:30:00+05:30",
        },
    )
    assert created.status_code == 201
    task = created.json()

    fetched = await client.get(
        f"/api/v1/tasks/{task['id']}",
        headers=headers,
    )
    assert fetched.status_code == 200

    updated = await client.put(
        f"/api/v1/tasks/{task['id']}",
        headers=headers,
        json={"version": task["version"], "status": "completed"},
    )
    assert updated.status_code == 200
    assert updated.json()["version"] == 2

    stale = await client.put(
        f"/api/v1/tasks/{task['id']}",
        headers=headers,
        json={"version": task["version"], "status": "cancelled"},
    )
    assert stale.status_code == 409
    assert stale.json()["error"]["code"] == "conflict"

    invalid = await client.post(
        "/api/v1/tasks",
        headers=headers,
        json={"title": "Naive", "due_at": "2026-12-20T10:30:00"},
    )
    assert invalid.status_code == 422


@pytest.mark.asyncio
async def test_idempotency_retry_and_key_conflict(client):
    headers = {
        "Authorization": "Bearer test-token",
        "Idempotency-Key": "create-task-1",
    }
    payload = {"title": "Retry safely"}

    first = await client.post(
        "/api/v1/tasks",
        headers=headers,
        json=payload,
    )
    second = await client.post(
        "/api/v1/tasks",
        headers=headers,
        json=payload,
    )

    assert first.status_code == 201
    assert second.status_code == 201
    assert first.json()["id"] == second.json()["id"]

    conflicting = await client.post(
        "/api/v1/tasks",
        headers=headers,
        json={"title": "Different content"},
    )
    assert conflicting.status_code == 409
    assert conflicting.json()["error"]["code"] == "idempotency_conflict"


@pytest.mark.asyncio
async def test_file_api_access_boundary_and_crud(client, tmp_path):
    headers = {"Authorization": "Bearer test-token"}
    workspace = tmp_path / "workspace"
    target = workspace / "api-note.txt"

    written = await client.post(
        "/api/v1/files/write",
        headers={
            **headers,
            "Idempotency-Key": "write-api-note",
        },
        json={
            "path": str(target),
            "content": "API file content",
        },
    )
    assert written.status_code == 201

    repeated = await client.post(
        "/api/v1/files/write",
        headers={
            **headers,
            "Idempotency-Key": "write-api-note",
        },
        json={
            "path": str(target),
            "content": "API file content",
        },
    )
    assert repeated.status_code == 201
    assert repeated.json() == written.json()

    read = await client.get(
        "/api/v1/files/read",
        headers=headers,
        params={"path": str(target)},
    )
    assert read.status_code == 200
    assert read.json()["content"] == "API file content"

    listed = await client.get(
        "/api/v1/files/list",
        headers=headers,
        params={"path": str(workspace)},
    )
    assert listed.status_code == 200
    assert listed.json()[0]["name"] == "api-note.txt"

    outside = tmp_path / "outside.txt"
    blocked = await client.get(
        "/api/v1/files/read",
        headers=headers,
        params={"path": str(outside)},
    )
    assert blocked.status_code == 403

    deleted = await client.request(
        "DELETE",
        "/api/v1/files",
        headers=headers,
        params={"path": str(target)},
    )
    assert deleted.status_code == 204


@pytest.mark.asyncio
async def test_request_id_and_structured_observability(client):
    health = await client.get(
        "/api/v1/health",
        headers={"X-Request-ID": "known-request-id"},
    )
    assert health.status_code == 200
    assert health.headers["X-Request-ID"] == "known-request-id"

    app = client._transport.app
    log_file = app.state.settings.data_dir / "logs" / "app.log"
    entries = [
        json.loads(line)
        for line in log_file.read_text(encoding="utf-8").splitlines()
    ]
    matching = [
        entry for entry in entries
        if entry["message"].startswith("api.request_details")
        and "known-request-id" in entry["run_id"]
    ]
    assert len(matching) == 1
    assert "/api/v1/health" in matching[0]["message"]
    assert "method=GET" in matching[0]["message"]
    assert "status=200" in matching[0]["message"]
    assert "duration_seconds=" in matching[0]["message"]


@pytest.mark.asyncio
async def test_request_size_limit(client):
    response = await client.post(
        "/api/v1/tasks",
        headers={"Authorization": "Bearer test-token"},
        content=("x" * 70000),
    )
    assert response.status_code == 413
    assert response.json()["error"]["code"] == "request_too_large"


@pytest.mark.asyncio
async def test_rate_limit_rejects_excess_requests(tmp_path):
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    async with engine.begin() as connection:
        await connection.run_sync(Base.metadata.create_all)

    settings = Settings.from_sources(
        environ={},
        overrides={
            "data_dir": tmp_path,
            "api_token": "test-token",
            "permitted_folders": [],
            "rate_limit_requests": 2,
            "rate_limit_window_seconds": 60,
        },
    )
    app = create_app(settings=settings, engine=engine)
    transport = ASGITransport(app=app)

    async with AsyncClient(
        transport=transport,
        base_url="http://test",
    ) as http:
        assert (await http.get("/api/v1/health")).status_code == 200
        assert (await http.get("/api/v1/health")).status_code == 200
        limited = await http.get("/api/v1/health")

    await engine.dispose()
    assert limited.status_code == 429
    assert limited.json()["error"]["code"] == "rate_limit_exceeded"
