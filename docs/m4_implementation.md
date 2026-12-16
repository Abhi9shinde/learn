# Milestone 4 — Background Jobs Implementation

## Scope and dependencies

M5 builds on M4's work limiter, jobs, and progress feed; M6 uses jobs for
imports that can resume and cancel; M7 uses jobs and the live progress feed
for run streaming. This implementation supplies those reusable primitives
only. It does not implement M5, M6, or M7 behavior.

Reuse the existing async SQLite engine/session factory, FastAPI application
lifespan, settings, bearer authentication, and structured M1 logger. The
existing `Workflow` model stores versioned workflow definitions, not execution
attempts or progress, so M4 adds a separate `Job` model and table.

## What this implementation provides

- Persistent jobs stored in the project's existing database, with IDs,
  statuses, attempt counts, timestamps, progress, errors, and checkpoints.
- An async worker started and stopped with FastAPI's application lifespan.
- Atomic job claiming and a configurable limit on simultaneous handlers.
- Retry of explicitly recoverable failures, with increasing delays and a
  finite attempt limit.
- Queued-job cancellation, cooperative cancellation for running jobs, and
  restart recovery for interrupted work.
- Progress retrieval through the API and a live, authenticated SSE feed.
- A `JobContext` that reuses the M3 permitted-folder access boundary for
  handlers that need to access user files.

No separate queue service, database configuration, dependency, or worker
process was introduced.

## Design

- One async worker is started and stopped with the API lifespan. A configurable
  concurrency limit bounds active handlers. Job handlers are async; they can
  use `asyncio.to_thread` through the job context for blocking file/CPU steps.
- A job stores its type, JSON input, state, attempt counts, timestamps,
  progress, cancellation request, last error, and a JSON checkpoint.
- The worker context exposes the M3 path resolver so file-processing handlers
  have a direct way to enforce permitted folders.
- A database-conditional claim changes a queued job to running atomically.
  Completion, cancellation, and failure each have explicit state updates.
- Only an explicit retryable exception is retried. There are three total
  attempts with 1-second then 2-second delays; other errors fail immediately.
- Handlers checkpoint only after a unit of work is safely committed. On
  restart, interrupted running jobs are requeued with their checkpoint intact.
  This is at-least-once execution: a future importer must use stable item IDs
  or idempotent writes as well as the checkpoint to avoid duplicate indexing.
- Running cancellation is cooperative: handlers check the context between
  work units. Queued cancellation is immediate. API shutdown stops new claims
  and drains active handlers; an abrupt process stop is handled by restart
  recovery.
- One authenticated Server-Sent Events endpoint polls persisted job snapshots
  and multiplexes updates for multiple jobs. Disconnecting the client ends
  only that stream; it does not cancel work.
- Lifecycle changes are written through the existing structured logger.

## Risks, assumptions, and unknowns

- This is a single local API process, not a distributed worker service. Do not
  run multiple API worker processes against the same database.
- M5–M7 job type names, payloads, and handler-specific checkpoint formats are
  not defined yet. The queue stays generic; later milestones register handlers.
- A checkpoint cannot make arbitrary external side effects exactly-once. A
  handler must commit each unit and checkpoint it in a safe order.
- Cancellation cannot forcibly stop a synchronous operation already running in
  a thread; handlers should divide work into cancellable units.
- The live feed reports current progress, not a permanent history of every
  intermediate message.

## Completion criteria

Use isolated SQLite databases to verify job persistence, atomic claiming,
bounded concurrency, success/failure, retry delays and exhaustion, queued and
running cancellation, restart recovery, checkpoint-based resume without
reprocessing completed units, and progress for multiple jobs. Verify an SSE
client can disconnect while a job continues. Run the existing M1–M3 suite and
apply the Alembic migration to a test and configured local database.

## Deliberately deferred

No scheduled/repeating jobs, missed-job policies, priorities, generic uploads,
token-generation endpoint, distributed broker, external worker process,
advanced caching, or performance benchmark. Add these only if a later
milestone or the full M4 evaluation specifically requires them.

## Implementation walkthrough

### Files and responsibilities

- `src/assistant/models/__init__.py` exports `Job` so the existing model
  registry and Alembic metadata can discover it.
- `src/assistant/models/job.py` defines the persisted `Job` record. Its fields
  hold the job type and JSON payload, lifecycle status, attempt limits,
  timestamps, progress, cancellation request, last error, and resume
  checkpoint. It is separate from `Workflow`, which stores workflow
  definitions rather than work currently being executed.
- `src/assistant/db/repositories/job_repository.py` reuses the existing
  repository base. `claim_next()` selects an eligible queued job and changes
  it to running in one conditional database update, so competing workers
  cannot both claim that row.
- `src/assistant/services/job_service.py` owns job state changes. `create()`
  validates and saves a queued job; `cancel()` immediately cancels queued jobs
  or requests cooperative cancellation for running jobs; `update_progress()`
  persists progress and checkpoints; `complete()` and `fail()` record terminal
  or retry states; `recover_interrupted()` handles jobs left running at
  startup.
- `src/assistant/services/job_worker.py` runs handlers. `JobWorker.start()`
  recovers interrupted work and starts the polling loop; `_run()` claims work
  up to the configured concurrency limit; `_execute()` runs one async
  handler, then records completion, cancellation, retry, or failure.
  `JobContext` gives handlers small helpers to report progress, save
  checkpoints, check cancellation, run blocking functions in a thread, and
  resolve file paths through the existing M3 access boundary.
- `src/assistant/schemas/jobs.py` validates job API input and shapes job and
  progress responses.
- `src/assistant/api/routers/jobs.py` adds authenticated create, list, status,
  cancel, and progress-stream endpoints. Creation is accepted only for a job
  type with a registered handler. `_progress_events()` polls persisted
  snapshots and sends changed states as SSE; closing a client stream does not
  cancel its job.
- `src/assistant/api/app.py` constructs one worker using the existing database
  session factory and starts/stops it in FastAPI's application lifespan. The
  optional `job_handlers` argument is the registration point for later
  milestone handlers.
- `src/assistant/config.py` adds the positive
  `ASSISTANT_JOB_WORKER_CONCURRENCY` setting. The existing settings loader
  still owns configuration; no second configuration mechanism was added.
- `alembic/versions/b7e19d6a4c02_add_background_jobs.py` adds the jobs table
  and its status/next-attempt index without changing existing tables.
- `tests/db/test_jobs.py`, `tests/api/test_api.py`,
  `tests/db/test_migrations.py`, and `tests/test_config.py` cover persistence,
  state changes, worker behavior, API access, migration, and configuration.
- `README.md` documents how to start the API/worker and how later milestones
  can register handlers.

The worker concurrency limit is configured through the existing settings
system using `ASSISTANT_JOB_WORKER_CONCURRENCY`; it defaults to `2` and must be
positive. The application factory accepts a `job_handlers` mapping. A job type
must have a registered handler before the API accepts a job of that type, so
the API does not return success for work it cannot execute.

### How a job moves through the system

1. The application starts. Its lifespan starts the worker, which recovers
   unfinished jobs before accepting new work.
2. A caller submits a job type and JSON payload. The API checks that a handler
   for that type is registered; `JobService.create()` stores the job as
   `queued`. Internal milestone services can use the same service directly.
3. The worker periodically claims eligible jobs. The database update changes
   `queued` to `running` and increments `attempts` atomically.
4. The handler receives its payload and `JobContext`. It reports progress and
   checkpoints as each safe unit of work completes, and checks for cancellation
   between units.
5. On success the job becomes `completed`. A `RetryableJobError` schedules
   another attempt after an increasing delay, up to `max_attempts`. Other
   exceptions are recorded as permanent failures; stored error text is passed
   through the existing sensitive-data redactor.
6. On shutdown the worker stops claiming new jobs and drains active handlers.
   If the process stops abruptly, the next startup requeues eligible running
   jobs without clearing their checkpoints. This is at-least-once execution:
   handlers must make each unit safe to repeat and save a checkpoint only
   after that unit is safely committed.

### How later milestones use this foundation

- **M5** can register model/agent job handlers, limit simultaneous work with
  the configured worker capacity, and read progress without adding a broker.
- **M6** can register document-import handlers that process one safe unit at a
  time, persist the next checkpoint, check cancellation, and use
  `JobContext.resolve_file_path()` before touching user files.
- **M7** can register workflow handlers and consume the same progress stream
  while the workflow itself remains independent of this queue implementation.

No LLM calls, document indexer, or LangGraph workflow is implemented here.

## Verification and running

The full test suite completed with **86 passed and 1 skipped**. The skipped
symlink test could not run because symlink creation is not permitted in the
test environment. The configured local database was migrated to
`b7e19d6a4c02`, and the `jobs` table was verified.

Apply migrations and start the API from the project root in PowerShell:

```powershell
.venv\Scripts\python.exe -m alembic upgrade head
.venv\Scripts\python.exe -m uvicorn assistant.api.app:create_app --factory --host 127.0.0.1 --port 8000
```

Starting the API also starts its worker. There is intentionally no separate
worker command. The default application currently has no job handlers
registered, so job types become runnable when a later milestone supplies
handlers through `create_app(job_handlers=...)`.
