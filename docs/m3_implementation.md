# Milestone 3 Implementation Plan

## Goal

Provide reusable application services and a local versioned HTTP API without moving business rules into FastAPI handlers.

## Architecture decisions

- Tasks, notes, and events use the existing SQLAlchemy repositories and session factory.
- Pydantic request and response models remain separate from SQLAlchemy models.
- API routes depend on services, not database objects.
- Stale updates use SQLAlchemy `version_id_col` and convert `StaleDataError` to conflict responses.
- Idempotency records use a unique key, method, and path, plus a hash of the request content.
- Permitted folders are resolved once into absolute paths. Every file operation resolves its candidate path and rejects it unless it is the permitted folder or inside it.
- Recurring events use the standard IANA `ZoneInfo` implementation and timezone-aware datetimes.
- Hooks append small, non-sensitive JSONL records and invoke in-process subscribers without allowing hook failures to fail application operations.
- Authentication is intentionally single-token and local; there is no user or password system.

## Assumptions and gaps

- `permitted_folders=[]` rejects all file operations.
- Recurrence supports daily, weekly, monthly, and yearly intervals plus `until` and `exceptions`.
- The API uses an in-memory fixed-window rate limiter; it is suitable for one local process and not Redis-backed distributed use.
- Idempotency applies to create-task, create-note, create-event, and file-write operations.
- A same-key/different-content request is rejected as a conflict.
- A concurrent duplicate idempotency insert relies on the database unique constraint; route-specific replay of an insert race is a remaining hardening item.
- Symlink behavior is implemented and tested where the host permits symlink creation.

## API version

The initial API is under `/api/v1/`. A future breaking API should be added under `/api/v2/`; `/api/v1/` should remain active for a documented deprecation period. Additive fields should be preferred before introducing a new version.

## Security and observability

- Bearer tokens are read from configuration and never written to hook or request log records.
- Request middleware adds `X-Request-ID`, enforces request size and rate limits, and records method, path, status, and duration.
- Unexpected exceptions return a generic 500 response and do not expose database internals or stack traces.
- API request logs do not record request bodies or personal file contents.

## Verification

Run:

```powershell
.venv\Scripts\python.exe -m pytest -q
.venv\Scripts\alembic.exe upgrade head
.venv\Scripts\alembic.exe current
```

The test suite is isolated from real user data through temporary databases and fixtures.

## Completion checklist

| M3 deliverable | Implementation | Verification |
|---|---|---|
| Task service | `src/assistant/services/task_service.py` | `tests/db/test_services.py` |
| Note service | `src/assistant/services/note_service.py` | `tests/db/test_services.py` |
| Calendar service | `src/assistant/services/event_service.py` | `tests/db/test_services.py` |
| File service and access boundary | `src/assistant/services/file_service.py`, `src/assistant/services/access.py` | `tests/db/test_file_service.py` |
| Pydantic schemas | `src/assistant/schemas/` | `tests/api/test_api.py` |
| Versioned FastAPI app | `src/assistant/api/app.py`, `src/assistant/api/routers/` | `tests/api/test_api.py` |
| Bearer authentication | `src/assistant/api/dependencies.py` | `tests/api/test_api.py` |
| Stale-update conflicts | Service version checks plus SQLAlchemy version columns | `tests/db/test_services.py`, `tests/api/test_api.py` |
| Idempotency persistence | `src/assistant/models/idempotency.py`, Alembic migration | `tests/db/test_idempotency_repository.py`, `tests/api/test_api.py` |
| DST recurrence and exceptions | `EventService` with `ZoneInfo` | `tests/db/test_services.py` |
| Request protection and observability | `src/assistant/api/middleware.py` | `tests/api/test_api.py` |
| Task and event hooks | `src/assistant/services/hooks.py` | `tests/db/test_hooks.py` |
| Consistent errors | `src/assistant/api/errors.py` | API tests |
