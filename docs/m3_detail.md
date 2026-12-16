# Milestone 3: Detailed Implementation Guide

This guide explains the M3 implementation currently in the repository: how the
folders fit together, what the important classes and functions do, why the
boundaries exist, and what the tests actually demonstrate. It is an explanation
of the implementation, not a claim that every M3 requirement is complete.

The API authentication dependency was recently updated to publish its bearer
scheme in OpenAPI. That lets Swagger UI display an **Authorize** button and lock
icons; the API still performs the actual token check on every protected
operation.

## 1. M3 in one picture

The intended dependency direction is:

```text
HTTP client
    |
    v
FastAPI router  ---- request/response validation ----> Pydantic schemas
    |
    v
Application service ---- rules, validation, version checks, history
    |
    v
SQLAlchemy repository ---- queries and persistence ----> SQLAlchemy models
    |
    v
SQLite
```

File operations take a separate path because they do not belong in the
relational database:

```text
HTTP file route -> FileService -> AccessBoundary -> local filesystem
```

Cross-cutting HTTP behavior is handled around the routes:

```text
Request -> RequestProtectionMiddleware -> FastAPI route -> Response
                 |                           |
                 +-- request id, size/rate   +-- auth dependency and errors
                     limits, request log
```

The service layer keeps application rules reusable. A future script or agent
could call a service without having to duplicate the rules in an HTTP handler.
The current project does not add an agent or LLM caller as part of M3.

## 2. Why the project is separated into folders

### `src/assistant/services/`

This directory contains operations and rules that are meaningful to the
application regardless of HTTP. For example, `TaskService.update` validates
task fields, checks the expected version, records history, and commits. The
route should not implement those rules itself.

### `src/assistant/api/`

This directory contains HTTP-specific work: URL routes, dependency injection,
authentication, HTTP status codes, middleware, and error response formatting.
Keeping it separate allows another caller to reuse a service without creating
an HTTP request.

### `src/assistant/schemas/`

Pydantic models define the public API shape. They are intentionally separate
from SQLAlchemy database models: an API request is not a database row, and
changes to one representation should not automatically change the other.

### `src/assistant/db/repositories/`

Repositories own data access. Services use the existing repositories rather
than repeating SQL queries. The caller/service owns transaction completion;
repositories generally add or flush records instead of deciding the entire
application transaction policy.

### `src/assistant/models/`

SQLAlchemy models describe persisted database records. M3 adds the
idempotency record model; task, note, and event models were already part of the
data layer and include version columns for optimistic concurrency.

### `tests/`

Tests are separated by layer: database/service tests, API tests, and existing
M1 integration tests. M3 tests use temporary directories and isolated SQLite
databases rather than the user's normal database.

## 3. Configuration

File: [`src/assistant/config.py`](../src/assistant/config.py)

`Settings` is a frozen dataclass: callers receive a validated configuration
object and should not mutate settings field-by-field after loading it.

M3-relevant settings include:

- `api_token`: one local bearer token; `None` means authentication is not
  configured and protected endpoints return 503.
- `permitted_folders`: resolved absolute paths that bound file operations.
- `host` and `port`: local server bind configuration.
- `rate_limit_requests` and `rate_limit_window_seconds`: fixed-window request
  limit settings.
- `max_request_bytes`: maximum accepted body size according to the middleware's
  current `Content-Length` check.

`Settings.from_sources` combines defaults, optional TOML, the project-root
`.env` file, process environment variables, and explicit overrides in that
order. Later sources override earlier ones. The `.env` file is loaded
automatically only when `environ` is omitted, which is the normal application
startup path. Passing `environ={}` or another mapping explicitly gives tests
and callers deterministic environment input without implicitly reading `.env`.
`_validated` parses values and rejects invalid settings before the application
starts. Folder values are resolved to absolute paths here, which makes later
comparisons consistent.

`SettingsManager` supports the pre-existing M1 runtime reload behavior. Some
settings are runtime-mutable, while settings such as the token and permitted
folders require a restart. M3 reuses this settings mechanism instead of
introducing a second configuration system.

Do not put a real token in source files or documentation. Configure it through
the local environment or private configuration, and do not share its value.

## 4. API data schemas

All API schemas are under [`src/assistant/schemas/`](../src/assistant/schemas/).
They define inputs and outputs, but do not access the database.

### Shared schema base

File: [`common.py`](../src/assistant/schemas/common.py)

- `APIModel` sets Pydantic's `from_attributes=True`. This lets response schemas
  read values from SQLAlchemy objects without making SQLAlchemy models inherit
  from Pydantic.
- `ErrorDetails` describes an error envelope's code, message, optional details,
  and request ID. The current exception handlers construct dictionaries with
  this general shape.

### Task schemas

File: [`tasks.py`](../src/assistant/schemas/tasks.py)

- `TaskCreate` describes fields accepted for task creation and provides
  defaults for description, status, priority, and tags.
- `Literal` restricts status and priority to supported values before service
  execution.
- The `due_at` validator rejects naive datetimes. An explicit offset or
  timezone is required so the stored value is not ambiguous.
- `TaskUpdate` requires the record's `version`. The client sends the version it
  read, allowing the service to reject stale writes. Optional fields make this
  a partial update; `exclude_unset=True` in the route distinguishes omitted
  values from fields intentionally sent as null.
- `TaskResponse` is the public representation returned to callers, including
  the current version.

### Note schemas

File: [`notes.py`](../src/assistant/schemas/notes.py)

- `NoteCreate` requires a bounded title and defaults body and tags.
- `NoteUpdate` carries the expected version and optional editable fields.
- `NoteResponse` includes timestamps and version but does not expose database
  implementation details.

### Event schemas

File: [`events.py`](../src/assistant/schemas/events.py)

- `EventCreate` requires start/end datetimes and a timezone name.
- Validators reject naive start/end values.
- `recurrence` is represented as a dictionary at the API boundary and checked
  more specifically by `EventService`.
- `EventUpdate` includes a version for stale-write detection.
- `EventResponse` represents the stored series.
- `EventOccurrence` represents one calculated occurrence returned by the
  occurrence endpoint.

### File schemas

File: [`files.py`](../src/assistant/schemas/files.py)

- `FileWriteRequest` accepts a path, text content, and optional encoding.
- File read/write responses return path and content/encoding as appropriate.
- `FileListItem` describes one directory entry.

These are text-file operations. The implementation is not a binary upload
system.

## 5. Application services

Services use repositories and apply application rules before committing. A
service owns a session and may commit its operation; the API dependency ensures
an unhandled error rolls back the current session.

### Task service

File: [`task_service.py`](../src/assistant/services/task_service.py)

`TaskService.__init__` binds the SQLAlchemy session to `TaskRepository` and
optionally receives a hook manager.

`create`:

1. Trims and validates the title.
2. Checks status and priority against allowed values.
3. Rejects a due time without timezone information.
4. Creates a task with a UUID, timestamps, defaults, and version 1.
5. Persists it through the repository.
6. Writes an initial history snapshot.
7. Commits.
8. Emits a `created` hook if a hook manager was supplied.

`get` converts a missing repository result into `NotFoundError`.
`list_all` delegates listing to the repository.

`update`:

1. Loads the row and compares its current version with `expected_version`.
2. Rejects unsupported change names and invalid values.
3. Saves the existing state in history before mutation.
4. Applies only supplied fields and refreshes `updated_at`.
5. Flushes/commits through the repository.
6. Converts SQLAlchemy `StaleDataError` into an application `ConflictError`
   and rolls back.
7. Emits an `updated` hook after a successful commit.

The explicit version comparison gives a clear early conflict response. The
SQLAlchemy version column remains important: it catches a race where another
writer changes the row after the service's initial read.

`delete` snapshots the row, deletes and commits it, then emits `deleted`.

### Note service

File: [`note_service.py`](../src/assistant/services/note_service.py)

The note service follows the same service/repository/history pattern as tasks:

- `create` trims and validates title, creates timestamps and version 1, stores
  a snapshot, and commits.
- `get` raises `NotFoundError` when the note is absent.
- `list_all` delegates to `NoteRepository`.
- `update` checks the expected version, validates allowed fields, snapshots
  before mutation, updates the timestamp, commits, and translates stale writes
  into `ConflictError`.
- `delete` snapshots before removing the row and committing.

Notes currently do not emit task/event hooks. M3's hook requirement names
tasks and calendar events.

### Calendar/event service

File: [`event_service.py`](../src/assistant/services/event_service.py)

`_timezone` constructs a standard-library `ZoneInfo` object and turns an
unknown IANA timezone name into a service validation error.

`_validate_datetimes` checks that start and end are timezone-aware and that the
end follows the start.

`_normalize_recurrence`:

- Accepts only daily, weekly, monthly, or yearly recurrence.
- Requires a positive integer interval.
- Normalizes datetime values for `until` and exceptions to ISO strings.
- Rejects naive exception and `until` datetimes.

`create` validates title/timezone/datetimes/recurrence, constructs the event,
persists it, saves history, commits, and emits a `created` event hook.

`get` and `list_all` use `EventRepository`.

`update` checks the expected version, validates the whitelist of editable
fields, validates the resulting dates and timezone, saves a prior snapshot,
applies changes, commits, translates `StaleDataError` to `ConflictError`, and
emits an `updated` hook.

`delete` snapshots and removes the event, commits, then emits `deleted`.

`_add_month` advances by calendar month while clamping a day such as the 31st
to the final day available in the target month. This prevents invalid dates
during monthly recurrence.

`list_occurrences`:

1. Validates the requested range.
2. Converts the event's start and end into its declared `ZoneInfo` timezone.
3. Iteratively calculates daily, weekly, monthly, or yearly candidates.
4. Stops at `until` or after the requested range.
5. Excludes occurrences whose ISO timestamp matches an exception.
6. Returns event ID, local occurrence start/end, and timezone.

This handles basic recurrence and a cancelled occurrence. The current
exception representation does **not** move an occurrence to a new time. The
DST test confirms offset changes while iterating a daily event, but broader
timezone and recurrence edge cases remain untested.

### File access boundary

Files: [`access.py`](../src/assistant/services/access.py) and
[`file_service.py`](../src/assistant/services/file_service.py)

`AccessBoundary.__init__` resolves all configured folders once. `resolve`
rejects every operation if the allow-list is empty, resolves the requested
candidate path, and accepts it only if it equals an allowed folder or is
within that folder's parent chain. This blocks straightforward `..` traversal
and neighboring-folder prefix tricks.

`FileService` calls the boundary before every file operation:

- `read_text` checks that the target is a file and returns decoded text.
- `write_text` requires the parent directory to exist and writes text.
- `list_directory` returns sorted directory entries.
- `delete_file` removes an allowed file.

Filesystem errors are translated to service-level errors rather than returned
as raw operating-system exceptions.

Security limitations to understand:

- Path resolution before an operation does not eliminate every possible
  time-of-check/time-of-use race if another local process changes symlinks
  concurrently.
- The symlink rejection test exists, but it was skipped in the current test
  environment because that environment disallowed symlink creation.
- File reads and writes are synchronous and can block the async event loop for
  sufficiently large files.
- The boundary currently governs files only, not task/note/event records. The
  implementation plan records this interpretation.

## 6. API application and routes

### Application factory

File: [`app.py`](../src/assistant/api/app.py)

`create_app` is a factory so tests can inject temporary settings and an
in-memory engine. If it creates its own engine, the lifespan handler disposes
of it on shutdown. It creates a session factory, stores shared objects on
`app.state`, installs middleware and exception handlers, defines health, and
mounts each router below `/api/v1`.

The `HTTPException` handler normalizes authentication and other explicitly
raised HTTP errors into the shared error envelope. The unexpected exception
handler returns a generic 500 message without stack traces or database
details.

The health endpoint is intentionally public and returns the API version.
Task, note, event, and file routers are separate modules so route concerns
remain grouped by resource.

### Authentication dependency and Swagger locks

File: [`dependencies.py`](../src/assistant/api/dependencies.py)

`get_session` opens one SQLAlchemy async session for a request. If the route
raises, it rolls back and re-raises; otherwise it closes the session.

`bearer_scheme = HTTPBearer(auto_error=False)` has two roles:

1. FastAPI includes an HTTP bearer security scheme in generated OpenAPI.
2. Swagger UI uses that declaration to show the **Authorize** control and
   lock icons.

`auto_error=False` leaves missing/malformed credentials to
`require_bearer_token`, so the project can return its own error envelope.

`require_bearer_token`:

1. Returns 503 if no token is configured.
2. Rejects missing credentials with 401.
3. Compares the supplied credential to the configured value using
   `secrets.compare_digest`.
4. Rejects invalid credentials with 401 and a `WWW-Authenticate: Bearer`
   response header.

The OpenAPI declaration is documentation for clients, not the enforcement
itself. The dependency still enforces the token on each protected route.
Routers apply it with `Depends(require_bearer_token)`. Health has no such
dependency, so it remains unlocked.

### Task routes

File: [`routers/tasks.py`](../src/assistant/api/routers/tasks.py)

- `GET /tasks`: authenticated list; delegates to `TaskService.list_all`.
- `POST /tasks`: authenticates, optionally checks an idempotency key, creates
  through `TaskService`, stores the replay response, and returns 201.
- `GET /tasks/{task_id}`: authenticated read; missing task maps to 404.
- `PUT /tasks/{task_id}`: removes `version` from update fields, preserves the
  supplied expected version, and delegates to `TaskService.update`.
- `DELETE /tasks/{task_id}`: delegates deletion and returns 204.

The route maps HTTP payloads into service arguments; it should not duplicate
the task's business validation.

### Note routes

File: [`routers/notes.py`](../src/assistant/api/routers/notes.py)

Provides authenticated list, create, get, update, and delete operations using
`NoteService`. Create supports an idempotency key. Update passes the expected
version separately from the changed fields. Delete returns 204.

### Event routes

File: [`routers/events.py`](../src/assistant/api/routers/events.py)

Provides authenticated event list, create, get, update, delete, and
`/{event_id}/occurrences` operations. The create route maps the public schema
field `timezone` to the service argument `timezone_name`. Occurrence queries
pass start/end datetimes through the service. Event create supports
idempotency.

### File routes

File: [`routers/files.py`](../src/assistant/api/routers/files.py)

Provides authenticated read, write, list, and delete operations. `file_service`
constructs a service using the configured permitted folders. File write
supports idempotency by opening a database session when a key is supplied.
File operations do not use SQLAlchemy repositories for file contents.

Because writing files happens synchronously from an async route, very large
writes may affect API responsiveness. M4/background work would be a more
appropriate place for long imports or large-file processing.

## 7. Consistent errors

File: [`errors.py`](../src/assistant/api/errors.py)

`error_body` standardizes the outer response structure:

```json
{
  "error": {
    "code": "...",
    "message": "...",
    "details": null,
    "request_id": "..."
  }
}
```

Handlers map:

- Pydantic request validation to 422 with safe field-level details.
- Missing records to 404.
- Conflicts, including stale updates, to 409.
- Service validation to 400.
- Permission failures to 403.
- Unexpected service errors to a generic 500.

The HTTP exception handler in `app.py` also covers auth responses and similar
HTTP-layer errors. Unexpected exceptions are not returned with traceback
details. The request ID helps correlate a response with logs.

## 8. Idempotent writes

Files: [`api/idempotency.py`](../src/assistant/api/idempotency.py),
[`models/idempotency.py`](../src/assistant/models/idempotency.py),
[`idempotency_repository.py`](../src/assistant/db/repositories/idempotency_repository.py),
and the M3 Alembic migration.

`request_hash` serializes the validated Pydantic payload and hashes it with
SHA-256. It stores a digest rather than the request body as the comparison
value.

`get_existing`:

1. Does nothing if no `Idempotency-Key` was supplied.
2. Validates key length.
3. Looks up the key scoped by method and path.
4. Compares the stored request hash to the current payload hash.
5. Raises 409 if the same key is reused for different content.
6. Returns the previously stored response body for a matching retry.

`save_response` stores the key/method/path, request hash, response status/body,
and timestamp, then commits.

`IdempotencyRecord` has a unique constraint across `(key, method, path)`.
That database constraint prevents two rows from representing the same scoped
key.

Current scope: task create, note create, event create, and file write. This
does not make every update/delete operation idempotent. Records currently have
no cleanup/retention policy. The lookup-then-create sequence has a race if two
identical requests insert concurrently: the unique constraint prevents
duplicates, but the losing request does not yet replay the winner's response
through route-specific recovery.

## 9. Request middleware and observability

File: [`middleware.py`](../src/assistant/api/middleware.py)

For each normal request, `RequestProtectionMiddleware.dispatch`:

1. Uses the caller's `X-Request-ID` or creates a UUID.
2. Saves it on request state so errors can return it.
3. Starts a high-resolution duration timer.
4. Rejects a request whose declared `Content-Length` exceeds the configured
   maximum.
5. Tracks request timestamps by client address and applies an in-memory
   fixed-window limit.
6. Calls the route and adds `X-Request-ID` to the response.
7. Logs path, method, status, and duration using the configured local logger,
   with the request ID as `run_id`.

`_json_response` builds a consistent error response for early 413 and 429
rejections and adds the request ID header.

Important limitations:

- Size checking currently relies on `Content-Length`; requests without a
  trustworthy length are not incrementally counted by this middleware.
- The limiter is per-process memory and resets on restart. That is suitable
  only for a single local process.
- Requests rejected early for size or rate return before the normal
  `api.request_details` log write, so they do not receive the same request log
  record.
- It is request-level structured logging. It does not use `RunTracker.track`
  to create an M1 run record for each HTTP request.

The logger itself is set up in the existing M1
[`logging_setup.py`](../src/assistant/logging_setup.py), which writes structured
JSON and redacts common credential patterns. M3 reuses that logger rather than
creating a second logging format.

## 10. Task and event hooks

File: [`hooks.py`](../src/assistant/services/hooks.py)

`HookManager` writes JSON Lines records to the configured data directory and
keeps in-process subscriber callbacks.

`emit` records only timestamp, record type, action, record ID, and version. It
does not include task titles, note bodies, file content, or the bearer token.
File-write failure is logged. Each subscriber is called independently; an
exception from one subscriber is logged and does not undo the already
committed application operation.

Task and event services emit created, updated, and deleted notifications after
successful database commits. This is a lightweight local hook mechanism; it is
not a durable external message broker or a cross-process subscription service.

## 11. Database changes and existing M2 behavior

### Idempotency migration

File: [`c4f2d8a1b6e3_add_idempotency_records.py`](../alembic/versions/c4f2d8a1b6e3_add_idempotency_records.py)

The migration creates the idempotency table and unique key constraint. Its
downgrade drops that table. The current database was upgraded to this revision
during the audit.

### Optimistic concurrency

Task, note, and event SQLAlchemy models configure `version_id_col`. SQLAlchemy
adds the version to update conditions and increments it after a successful
write. If another writer has changed the row, the stale write raises
`StaleDataError`. Services convert it to a conflict response rather than
allowing a silent overwrite.

### History

Services call the existing M2 `snapshot_record` before update/delete and on
creation. The M2 history helper stores a JSON snapshot and version in
`record_history`. M3 reuses it; it does not invent a separate history system.

The authenticated history API exposes those snapshots:

- `GET /api/v1/history/{record_type}/{record_id}` returns saved snapshots in
  version order, including each version's timestamp and record fields.
- `POST /api/v1/history/{record_type}/{record_id}/restore` accepts
  `{"version": 1}` and restores that snapshot. Before applying it, the helper
  saves the record's current state as another history entry.

The M3 task, note, and event services currently create snapshots. A valid
record type with no saved snapshots returns an empty list. Restoring requires
the current record to exist; this endpoint does not recreate records that
were deleted. Missing records or versions return 404, and unsupported record
types are rejected. Datetimes in stored snapshots are decoded for API output.

### M2 features not replaced by M3

M2 search, retention, repositories, and existing records continue to exist.
Search indexing is an explicit repository operation; M3 task/note/event
services do not automatically synchronize every change into the FTS index.
That is a limitation of the current integration, not evidence that the M2
search repository is absent.

The `62336b91add7` migration adds version fields. Task and workflow version
columns use a server default of `1`, so existing rows receive a valid initial
version during upgrade, matching the other versioned tables.

## 12. What the tests prove

### API tests

File: [`tests/api/test_api.py`](../tests/api/test_api.py)

- `test_health_and_authentication`: health is public; missing and invalid
  bearer tokens are rejected.
- `test_task_api_crud_stale_conflict_and_validation`: task creation/read/update,
  version increment, stale update 409, and naive due-time rejection.
- `test_history_api_lists_versions_and_restores_selected_version`: lists
  snapshots, restores an earlier note version, verifies the restored record,
  and checks missing-version and unsupported-type responses.
- `test_idempotency_retry_and_key_conflict`: repeated create with same key and
  content returns the same task; changed content with that key is rejected.
- `test_file_api_access_boundary_and_crud`: file write/read/list/delete,
  idempotent write, and outside-path denial.
- `test_request_id_and_structured_observability`: request ID header and normal
  request log fields.
- `test_request_size_limit`: oversized declared body gets 413.
- `test_rate_limit_rejects_excess_requests`: requests beyond the configured
  fixed-window count get 429.

The API fixture uses an in-memory SQLite database and a temporary allowed
workspace. The tests do not send requests to the actual user database.

### Service and filesystem tests

Files: [`tests/db/test_services.py`](../tests/db/test_services.py) and
[`tests/db/test_file_service.py`](../tests/db/test_file_service.py)

They verify task service validation and stale conflicts, note CRUD/missing
records, event timezone validation and basic DST/exception behavior, task
history snapshots, file CRUD, traversal rejection, empty allow-list behavior,
and symlink escape rejection when the host permits creating symlinks.

### Concurrency and idempotency repository tests

Files: [`tests/db/test_concurrency.py`](../tests/db/test_concurrency.py) and
[`tests/db/test_idempotency_repository.py`](../tests/db/test_idempotency_repository.py)

Concurrency tests use two independent sessions against the same isolated test
database, demonstrate a successful first commit, a stale second commit, and
preservation of the first writer's value. Repository tests cover idempotency
lookup and database-level uniqueness.

### Hooks, config, logging

- [`tests/db/test_hooks.py`](../tests/db/test_hooks.py) verifies task change
  events, absence of private fields in the hook record, and subscriber failure
  isolation.
- [`tests/test_config.py`](../tests/test_config.py) verifies environment
  loading and validation for M3 settings.
- [`tests/test_observability.py`](../tests/test_observability.py) and
  [`tests/integration/test_m1.py`](../tests/integration/test_m1.py) verify the
  pre-existing M1 logger and run tracker.

The audit run completed with **68 passed and 1 skipped**. The skipped test is
the symlink test because the current host did not permit symlink creation.

## 13. Known gaps and limits to explain honestly

1. Recurrence exceptions can cancel an occurrence but cannot move one to a
   different time.
2. The in-memory fixed-window limiter is process-local and resets on restart.
3. Request-size enforcement checks `Content-Length`, not bytes streamed while
   receiving a request.
4. Early 413/429 responses are not written through the normal request-detail
   logging path.
5. Idempotency is limited to selected create/write routes, has no cleanup
   policy, and does not recover transparently from concurrent duplicate
   inserts.
6. Event-hook behavior exists in the service, but the hook test specifically
   exercises task changes, not event changes.
7. Note and event API CRUD routes do not have the same direct API-test breadth
   as task routes.
8. The symlink-specific boundary test was skipped in this environment.
9. File operations are synchronous and may block for large files.
10. Existing populated-database migration compatibility for the task/workflow
    version columns is not verified.
11. The access boundary is for filesystem operations only; records are not
    scoped to folders or workspaces.
12. `RunTracker` exists from M1, but request middleware records requests via
    structured logging rather than creating a separate `RunTracker` entry for
    each request.

These limitations do not mean the corresponding files or functions are
missing. They distinguish implemented behavior from behavior that is either
not implemented or not proven by a test.

## 14. Run the verification commands

From `C:\learn` in PowerShell:

```powershell
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\alembic.exe upgrade head
.\.venv\Scripts\alembic.exe current
```

Expected migration revision after upgrade:

```text
c4f2d8a1b6e3 (head)
```

To run just the API test file:

```powershell
.\.venv\Scripts\python.exe -m pytest -q tests\api\test_api.py
```

## 15. Useful end-to-end mental model

For a protected task creation:

1. Swagger/client sends JSON and `Authorization: Bearer <local-token>`.
2. Middleware assigns a request ID, applies configured request checks, and
   starts timing the request.
3. `HTTPBearer` makes the security requirement visible in OpenAPI; the
   `require_bearer_token` dependency compares the supplied token against
   configuration.
4. Pydantic validates the JSON as `TaskCreate`.
5. The route checks for an idempotency replay if a key was supplied.
6. `TaskService.create` validates application rules and constructs a task.
7. `TaskRepository` persists it; history is saved; the service commits.
8. The hook manager emits a minimal task-created event.
9. The route serializes the SQLAlchemy object as `TaskResponse` and stores the
   idempotent response if requested.
10. Middleware adds the request ID header and logs method, path, status, and
    duration.

This sequence is the main architectural reason M3 has separate schemas,
routers, services, repositories, models, middleware, and hooks: each layer
owns one kind of responsibility, and the same application rules can be reused
without making HTTP the only way to invoke them.
