import json

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient
from sqlalchemy import update
from sqlalchemy.ext.asyncio import create_async_engine

from assistant.api.app import create_app
from assistant.api.routers.jobs import _progress_events
from assistant.config import Settings
from assistant.db.base import Base
from assistant.models.job import Job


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

    async def api_test_job_handler(payload, context):
        return None

    app = create_app(
        settings=settings,
        engine=engine,
        job_handlers={
            "document_import": api_test_job_handler,
            "agent_run": api_test_job_handler,
        },
    )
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
async def test_app_lifespan_starts_and_stops_job_worker(api_app):
    worker = api_app.state.job_worker
    assert worker._runner is None

    async with api_app.router.lifespan_context(api_app):
        assert worker._runner is not None
        assert not worker._runner.done()

    assert worker._runner is None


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
async def test_history_api_lists_versions_and_restores_selected_version(client):
    headers = {"Authorization": "Bearer test-token"}
    created = await client.post(
        "/api/v1/notes",
        headers=headers,
        json={"title": "Original title", "body": "Original body"},
    )
    note_id = created.json()["id"]

    updated = await client.put(
        f"/api/v1/notes/{note_id}",
        headers=headers,
        json={"version": 1, "title": "Updated title"},
    )
    assert updated.status_code == 200

    history = await client.get(
        f"/api/v1/history/note/{note_id}",
        headers=headers,
    )
    assert history.status_code == 200
    assert len(history.json()) == 2
    assert history.json()[0]["snapshot"]["title"] == "Original title"
    assert "__datetime__" not in history.text

    restored = await client.post(
        f"/api/v1/history/note/{note_id}/restore",
        headers=headers,
        json={"version": 1},
    )
    assert restored.status_code == 200
    assert restored.json()["restored_from_version"] == 1
    assert restored.json()["snapshot"]["title"] == "Original title"
    assert restored.json()["record_version"] == 3

    current = await client.get(f"/api/v1/notes/{note_id}", headers=headers)
    assert current.json()["title"] == "Original title"

    missing_version = await client.post(
        f"/api/v1/history/note/{note_id}/restore",
        headers=headers,
        json={"version": 99},
    )
    assert missing_version.status_code == 404

    unsupported_type = await client.get(
        f"/api/v1/history/unsupported/{note_id}",
        headers=headers,
    )
    assert unsupported_type.status_code == 400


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


@pytest.mark.asyncio
async def test_job_api_create_status_cancel_and_progress_stream(
    client,
    api_app,
):
    headers = {"Authorization": "Bearer test-token"}
    first = await client.post(
        "/api/v1/jobs",
        headers=headers,
        json={"job_type": "document_import", "payload": {"folder": "allowed"}},
    )
    second = await client.post(
        "/api/v1/jobs",
        headers=headers,
        json={"job_type": "agent_run", "payload": {}},
    )

    assert first.status_code == 202
    assert second.status_code == 202
    assert first.json()["status"] == "queued"

    unknown_type = await client.post(
        "/api/v1/jobs",
        headers=headers,
        json={"job_type": "unregistered", "payload": {}},
    )
    assert unknown_type.status_code == 400
    assert unknown_type.json()["error"]["message"] == (
        "No handler is registered for this job type."
    )

    fetched = await client.get(
        f"/api/v1/jobs/{first.json()['id']}",
        headers=headers,
    )
    assert fetched.status_code == 200
    assert fetched.json()["job_type"] == "document_import"
    async with api_app.state.session_factory() as session:
        await session.execute(
            update(Job)
            .where(Job.id == second.json()["id"])
            .values(status="running")
        )
        await session.commit()

    class ConnectedRequest:
        app = api_app

        async def is_disconnected(self):
            return False

    stream = _progress_events(ConnectedRequest())
    first_update = json.loads((await anext(stream)).removeprefix("data: "))
    second_update = json.loads((await anext(stream)).removeprefix("data: "))
    await stream.aclose()

    assert {first_update["id"], second_update["id"]} == {
        first.json()["id"],
        second.json()["id"],
    }

    cancelled = await client.post(
        f"/api/v1/jobs/{first.json()['id']}/cancel",
        headers=headers,
    )
    assert cancelled.status_code == 200
    assert cancelled.json()["status"] == "cancelled"

    still_queued = await client.get(
        f"/api/v1/jobs/{second.json()['id']}",
        headers=headers,
    )
    assert still_queued.json()["status"] == "running"
