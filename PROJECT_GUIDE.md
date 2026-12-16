# Project Guide — Local Desktop Assistant
## Detailed explanation of the current repository, architecture, code, and decisions

> **Scope of this guide:** This document describes the contents of the uploaded `learn` repository ZIP as inspected for this guide. It documents the code that is actually present, not every feature that has merely been discussed. The current repository contains the M1 foundation/configuration/observability work and a substantial M2 data layer. It does **not** yet contain the M3 service layer or FastAPI routers, nor M4 background-job functionality.
>
> **Important verification note:** The uploaded archive includes an `assistant.db` whose Alembic revision is `62336b91add7`. The test suite could not be executed in the inspection environment because `aiosqlite` was not installed there. Therefore, this guide explains the tests that exist, but does not claim that they all pass.

---

# 1. What this project is

The project is a Python-based, local-first assistant backend. The current implementation is the foundation on which later assistant capabilities will be built.

The database currently has models for:

- Conversations
- Messages
- Tasks
- Events
- Notes
- Memories
- Workflows
- Record history

The project uses SQLite for local persistence and SQLAlchemy's asynchronous API for database access. Alembic manages schema changes. Repository classes provide a data-access interface. Separate modules provide configuration, logging, and run-level observability.

At this stage, these are **data and foundation capabilities**. The repository does not yet implement a complete conversational assistant, an LLM gateway, FastAPI routes, a service layer, a frontend, or background job execution.

## The big-picture flow

The current data-layer design can be understood as:

```text
Application code / future service layer
                 |
                 v
       Repository classes
                 |
                 v
       Async SQLAlchemy Session
                 |
                 v
          SQLite database
```

Supporting pieces:

```text
Settings ------------------> engine / logs / data locations
Alembic -------------------> database schema changes
RunTracker ----------------> runs.jsonl
Structured logger ---------> logs/app.log
```

Why separate these responsibilities?

- Models describe what data looks like.
- Repositories perform database operations.
- Sessions manage a unit of database work.
- The engine manages database connections.
- Alembic changes the schema over time.
- Configuration decides where data lives and how the app behaves.
- Logging and observability help diagnose what happened.

This separation means later code can add application rules without placing all behavior inside database models or HTTP endpoints.

---

# 2. Current repository structure

The uploaded archive contains the following relevant structure (generated caches, `.git`, and the local database file are omitted here):

```text
learn/
├── .env.example
├── .gitignore
├── config.example.toml
├── pyproject.toml
├── README.md
├── alembic.ini
├── alembic/
│   ├── env.py
│   ├── README
│   ├── script.py.mako
│   └── versions/
│       ├── 541af8a66ef6_initial_schema.py
│       └── 62336b91add7_initial_schema2.py
├── src/
│   └── assistant/
│       ├── __init__.py
│       ├── config.py
│       ├── logging_setup.py
│       ├── observability.py
│       ├── db/
│       │   ├── __init__.py
│       │   ├── base.py
│       │   ├── engine.py
│       │   ├── session.py
│       │   ├── history.py
│       │   ├── retention.py
│       │   ├── search.py
│       │   └── repositories/
│       │       ├── base_repository.py
│       │       ├── conversation_repository.py
│       │       ├── event_repository.py
│       │       ├── history_repository.py
│       │       ├── memory_repository.py
│       │       ├── message_repository.py
│       │       ├── note_repository.py
│       │       ├── search_repository.py
│       │       ├── task_repository.py
│       │       └── workflow_repository.py
│       └── models/
│           ├── __init__.py
│           ├── conversation.py
│           ├── event.py
│           ├── memory.py
│           ├── message.py
│           ├── note.py
│           ├── record_history.py
│           ├── task.py
│           └── workflow.py
└── tests/
    ├── conftest.py (under tests/db)
    ├── db/
    │   ├── conftest.py
    │   ├── test_note_repository.py
    │   ├── test_search.py
    │   └── test_transactions.py
    ├── integration/
    │   └── test_m1.py
    ├── unit/
    │   └── test_db.py
    ├── test_config.py
    ├── test_logging_setup.py
    └── test_observability.py
```

## What each folder means

### `src/assistant/`

The actual Python package. The `src` layout keeps importable application code separate from project configuration, tests, and documentation.

### `src/assistant/models/`

SQLAlchemy ORM model classes. Each class describes a database table and its columns.

### `src/assistant/db/`

Database infrastructure and data-layer behavior: engine creation, session creation, repository implementations, search, history, and retention.

### `src/assistant/db/repositories/`

Classes that encapsulate common database access patterns for each model.

### `alembic/`

Database migration environment and versioned schema-change scripts.

### `tests/`

Automated tests. Unit tests isolate individual helpers; database tests use test databases; integration tests verify multiple foundation components working together.

---

# 3. Python packaging and dependencies — `pyproject.toml`

The file contains:

```toml
[build-system]
requires = ["setuptools>=68", "wheel"]
build-backend = "setuptools.build_meta"

[project]
name = "local-assistant"
version = "0.1.0"
description = "Local-first assistant project"
requires-python = ">=3.12"
dependencies = [
    "SQLAlchemy>=2.0,<3.0",
    "aiosqlite>=0.20,<1.0",
    "alembic>=1.13,<2.0",
    "pydantic>=2.7,<3.0",
]

[project.optional-dependencies]
dev = [
    "pytest>=8,<9",
    "pytest-cov>=5,<7",
    "pytest-asyncio>=0.23,<2"
]

[tool.setuptools.packages.find]
where = ["src"]

[tool.pytest.ini_options]
testpaths = ["tests"]
pythonpath = ["src"]
addopts = "-ra"
```

## Line-by-line / section explanation

### `[build-system]`

This section tells Python packaging tools how to build/install the project.

- `requires = ["setuptools>=68", "wheel"]`: build-time tools. `setuptools` discovers and packages the Python project; `wheel` supports wheel packaging.
- `build-backend = "setuptools.build_meta"`: selects setuptools' standards-based build backend.

### `[project]`

This section contains package metadata.

- `name`: distribution/package name used by packaging tools. It is not necessarily the Python import name.
- `version`: current project package version.
- `description`: short package description.
- `requires-python = ">=3.12"`: declares Python 3.12 or newer as supported.

### `dependencies`

- `SQLAlchemy>=2.0,<3.0`: ORM and SQL toolkit. The range permits SQLAlchemy 2.x but excludes a future incompatible major release.
- `aiosqlite>=0.20,<1.0`: asynchronous SQLite driver. SQLAlchemy uses it for `sqlite+aiosqlite` URLs.
- `alembic>=1.13,<2.0`: database migration tool.
- `pydantic>=2.7,<3.0`: data validation library. It is listed as a dependency, but the current uploaded source does not yet contain application/API Pydantic schemas. Do not infer that M3 schemas already exist.

### `[project.optional-dependencies]`

- `dev` is an optional dependency group for development/testing tools.
- `pytest` runs tests.
- `pytest-cov` measures test coverage.
- `pytest-asyncio` allows pytest tests to execute async functions.

### Setuptools package discovery

`where = ["src"]` tells setuptools to discover Python packages inside `src`, matching the source layout.

### Pytest configuration

- `testpaths = ["tests"]`: pytest looks for tests in the `tests` directory.
- `pythonpath = ["src"]`: adds `src` to the test import path, allowing imports such as `from assistant...`.
- `addopts = "-ra"`: prints a short summary of skipped, xfailed, and failed tests.

## Install commands

From the repository root in Windows PowerShell:

```powershell
python --version
python -m venv .venv
.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -e ".[dev]"
```

Why `pip install -e ".[dev]"`?

- `-e` installs the project in editable mode. Changes to source files are used without reinstalling the package each time.
- `.` means the current directory's project.
- `[dev]` requests the optional development dependencies as well.

The existing README says `pip install -e .`, which installs core dependencies but does not explicitly request the `dev` extras. For a developer machine that needs pytest, use `pip install -e ".[dev]"`.

---

# 4. Configuration — `config.py`

Configuration is a major M1 foundation. It avoids scattering paths, log levels, and environment choices throughout the code.

## Configuration precedence

The `Settings.from_sources()` method applies values in this order:

1. Built-in defaults.
2. TOML configuration file, if supplied.
3. Environment variables.
4. Explicit overrides.

A later source wins over an earlier source. This makes deployment/testing overrides possible without editing the default code.

## `get_project_root()`

```python
def get_project_root() -> Path:
    return Path(__file__).resolve().parents[2]
```

- `__file__` is the path of `config.py`.
- `resolve()` makes it an absolute normalized path.
- `parents[2]` moves upward from `src/assistant/config.py` to the repository root.
- The function supplies the default data directory in the current code.

## Error classes

```python
class ConfigurationError(ValueError):
    ...
class RestartRequiredError(ConfigurationError):
    ...
```

These named exceptions distinguish configuration problems from unrelated errors.

- `ConfigurationError` represents missing, malformed, unknown, or invalid configuration.
- `RestartRequiredError` is a more specific configuration error used when a reload tries to change a setting that cannot safely change while running.

## `Settings` dataclass

```python
@dataclass(frozen=True)
class Settings:
```

- `@dataclass` creates useful methods such as initialization and equality.
- `frozen=True` makes settings immutable after construction. Code cannot casually mutate one setting in place; it must construct a validated replacement.

Fields:

- `app_name`: displayed/application identity.
- `environment`: development, testing, or production.
- `data_dir`: local directory for persistent data.
- `log_level`: logging threshold.
- `observability_enabled`: whether observability should be enabled by application wiring.

Defaults are safe starting values for local development. The current source's default `data_dir` is the project root; the example environment/TOML files instead suggest `~/.local-assistant`. The actual value depends on which configuration sources the application passes to `from_sources()`.

## `Settings.from_sources()`

This method assembles configuration.

- `fields(cls)` reads dataclass fields so defaults can be collected without duplicating every value.
- The `values` dictionary starts with defaults.
- If `config_file` is provided, `Path(...).expanduser()` expands `~`.
- `is_file()` checks that the requested config file exists.
- `tomllib.load()` parses TOML from a binary file handle.
- Parsing and file errors are wrapped as `ConfigurationError` so callers get one clear configuration-error type.
- The TOML root must be a dictionary/table.
- `environ` allows tests to inject a controlled environment. If it is not provided, the real process environment `os.environ` is used.
- `env_mapping` maps environment variable names to Settings field names.
- Only known environment variables in that mapping are read.
- Explicit `overrides` are applied last, giving them highest priority.
- `_validated()` converts values to their expected types and rejects invalid values.

## `Settings._validated()`

This method is the validation boundary.

- It compares supplied keys against actual dataclass field names and rejects unknown keys. This catches spelling mistakes rather than silently ignoring them.
- `app_name` must be a non-empty string.
- `environment` is normalized to lowercase and restricted to `development`, `testing`, or `production`.
- `log_level` is normalized to uppercase and restricted to supported Python logging levels.
- `observability_enabled` accepts actual booleans or recognized string forms such as `"true"` and `"false"`. Ambiguous strings are rejected.
- `data_dir` is converted to a `Path`, `~` is expanded, and the path is resolved.
- A new immutable `Settings` object is returned only after validation succeeds.

Why validate centrally? It means downstream code can rely on the settings object having known types and allowed values.

## `SettingsManager`

This class holds the active configuration and supports controlled reloads.

- `RUNTIME_MUTABLE` lists settings allowed to change without restarting: `log_level` and `observability_enabled`.
- `RESTART_REQUIRED` lists settings that require restart: `app_name`, `environment`, and `data_dir`.
- The constructor stores the current settings and the sources needed for future reload.
- `RLock` protects reads/reloads if multiple threads access the manager.
- `current` returns the current immutable settings while holding the lock.
- `reload()` reads candidate settings first, then checks whether restart-required settings changed.
- If any restart-required setting changed, it raises `RestartRequiredError` and leaves the current settings untouched.
- Otherwise, it atomically replaces the active settings object.

Why not reload every setting live? Changing a data directory while components are already holding database connections or file paths could split application state across locations. The code therefore distinguishes safe runtime settings from restart-required ones.

---

# 5. Example configuration files

## `.env.example`

```dotenv
ASSISTANT_APP_NAME=Local Assistant
ASSISTANT_ENVIRONMENT=development
ASSISTANT_DATA_DIR=~/.local-assistant
ASSISTANT_LOG_LEVEL=INFO
ASSISTANT_OBSERVABILITY_ENABLED=true
```

This is a template showing the supported environment variable names. It contains example values, not credentials.

The current `Settings.from_sources()` reads the process environment; it does not itself load a `.env` file. If a real `.env` file is to be used, some startup code or an external environment-loading mechanism must populate `os.environ`. Do not assume `.env` loading is automatic just because `.env.example` exists.

## `config.example.toml`

This provides the same settings in TOML format:

```toml
app_name = "Local Assistant"
environment = "development"
data_dir = "~/.local-assistant"
log_level = "INFO"
observability_enabled = true
```

The comment explains that environment variables and explicit overrides take precedence over TOML.

To use this file, application startup must pass its path to `Settings.from_sources(config_file=...)`. The function does not automatically discover this example file.

---

# 6. Logging — `logging_setup.py`

Logging records application events for diagnosis.

## Secret redaction

`_SECRET_PATTERN` is a regular expression that looks for common credential labels such as password, secret, token, API key, and authorization, followed by a value.

`_BEARER_PATTERN` detects bearer-token text.

`redact_sensitive_data()` applies those patterns and replaces the detected values with `[REDACTED]`.

Why? Logs can be retained and inspected later. A token written to a log becomes another copy of a secret that must be protected.

This is a defensive filter, not a guarantee that every possible secret format will be detected. Code should still avoid logging secrets in the first place.

## `RedactionFilter`

A logging filter runs before a log record is written.

- `record.getMessage()` formats the message.
- The message is redacted.
- `record.args = ()` prevents the original formatting arguments from being applied again after the message has been rewritten.

This is intended to reduce the chance of sensitive values being written to the log.

## `JSONFormatter`

The formatter converts each log record into JSON.

It records:
- UTC timestamp derived from `record.created`.
- Severity level.
- Logger name.
- Message.
- Optional `run_id`.
- Optional formatted exception information, passed through redaction.

JSON is useful because each line can be parsed as a structured record by tools or scripts.

## `configure_logging(settings)`

- Creates `<data_dir>/logs`.
- Gets the named `assistant` logger.
- Applies the configured log level.
- Sets `propagate = False` to avoid duplicate output through parent loggers.
- Removes and closes old handlers before adding a new one. This prevents duplicate log entries if logging configuration is called more than once.
- Creates a rotating file handler at `logs/app.log`.
- `maxBytes=5 MiB` limits one log file's size.
- `backupCount=3` retains a limited number of rotated files.
- UTF-8 ensures predictable text encoding.
- The JSON formatter and redaction filter are attached to the handler.

---

# 7. Run-level observability — `observability.py`

Logging and observability are related but not identical.

- A log entry records an event/message.
- A run record describes one unit of work from start to finish.

## `utc_now()`

Returns the current UTC time as an ISO-8601 string. UTC avoids ambiguity caused by local machine time zones.

## `Run` dataclass

Fields:
- `run_id`: unique identifier for this run.
- `started_at`: start timestamp.
- `status`: starts as `"running"`.
- `duration_seconds`: filled in when the run ends.
- `cost`: optional cost value supplied by the caller.

The defaults allow a run to be created with only its identifier and start time.

## `RunTracker`

The constructor chooses `<data_dir>/runs/runs.jsonl` and creates the parent directory.

`_save()` writes one JSON object per line. JSONL means JSON Lines: each line is an independent JSON record, so the file can be appended to without rewriting the entire history.

The record contains:
- run ID
- start time
- finish time
- final status
- duration
- optional cost

`track()` is a context manager:

```python
with tracker.track() as run:
    ...
```

The context manager:
1. Generates a UUID.
2. Records the start time.
3. Uses `time.monotonic()` to measure elapsed duration. A monotonic clock is suitable for elapsed time because wall-clock changes do not make the duration jump backward or forward.
4. Marks the run completed if the body exits normally.
5. Marks it failed if an exception escapes.
6. Re-raises the exception instead of hiding it.
7. In `finally`, calculates duration and saves the record whether the operation succeeded or failed.

Important current limitation: `RunTracker` is synchronous and appends to a local file. It is not yet integrated into an HTTP middleware or background-job system because those later components are not present in this repository.

---

# 8. SQLAlchemy foundation

## `db/base.py`

```python
from sqlalchemy.orm import DeclarativeBase

class Base(DeclarativeBase):
    ...
```

`DeclarativeBase` is SQLAlchemy 2's base class for declarative ORM models.

Every model inherits from `Base`. SQLAlchemy registers each model's table metadata under `Base.metadata`.

Alembic uses that metadata to compare the current database schema with the model definitions when generating migrations.

The base class is intentionally small. It centralizes the shared ORM base without putting business logic into it.

## `db/engine.py`

### `sqlite_url(database)`

This helper accepts either:
- A filesystem path, or
- An already-formed SQLite async URL.

If the input starts with `sqlite+`, it is preserved. Otherwise:
- Convert to `Path`.
- Expand `~`.
- Resolve to an absolute path.
- Convert path separators to URL-friendly forward slashes.
- Prefix with `sqlite+aiosqlite:///`.

Why? Callers can supply a convenient path without repeating URL formatting logic.

### `create_database_engine()`

`create_async_engine()` creates SQLAlchemy's asynchronous engine.

- `echo` controls SQL statement echoing for debugging.
- `connect_args` passes driver options. The default timeout is five seconds.
- The engine does **not** create tables and does **not** run Alembic migrations. This is intentional: schema lifecycle belongs to Alembic, not engine construction.

The `connect` event listener runs whenever a DBAPI connection is created.

It executes:
- `PRAGMA foreign_keys=ON`: SQLite does not enforce foreign-key constraints unless enabled per connection. This turns enforcement on.
- `PRAGMA busy_timeout=5000`: SQLite waits up to 5,000 milliseconds when the database is busy before returning a lock/busy error.

The cursor is closed after the PRAGMA statements.

## `db/session.py`

`create_session_factory(engine)` creates an `async_sessionmaker`.

- The factory is bound to the supplied engine.
- `class_=AsyncSession` explicitly selects SQLAlchemy's async session type.
- `expire_on_commit=False` keeps already-loaded object attributes available after commit. Without this, SQLAlchemy normally expires them and later attribute access may trigger a refresh.

The docstring says transaction ownership belongs to callers. This is an important design choice: repositories flush changes, but the calling application decides whether to commit or roll back.

## `db/__init__.py`

This file re-exports the common database setup API:
- `Base`
- `create_database_engine`
- `create_session_factory`
- `sqlite_url`

This gives other modules a shorter, stable import path.

---

# 9. SQLAlchemy models — what each table represents

All models use SQLAlchemy 2 typed mappings:
- `Mapped[T]` describes the Python type of an ORM-mapped attribute.
- `mapped_column()` defines the database column.
- `nullable=False` means the database requires a value.
- `primary_key=True` makes a column the row's identity.
- `String(n)`, `Text`, `Integer`, `Boolean`, `DateTime`, and `JSON` describe database column types.

## `Conversation` — `models/conversation.py`

Table: `conversations`

- `id`: string primary key, maximum length 64.
- `started_at`: required timestamp.
- `incognito`: required boolean; Python-side default false.
- `learning_paused`: required boolean; Python-side default false.
- `version`: integer version field, default 1.
- `__mapper_args__ = {"version_id_col": version}`: tells SQLAlchemy to use this column for optimistic version checking.

Why a conversation table? Messages need a parent conversation so they can be grouped together.

## `Message` — `models/message.py`

Table: `messages`

- `id`: auto-increment integer primary key.
- `conversation_id`: required foreign key to `conversations.id`.
- `ondelete="CASCADE"`: database-level rule that deleting a conversation also deletes its messages, when foreign-key enforcement is enabled.
- `index=True`: creates an index on `conversation_id`, helping queries that fetch messages for one conversation.
- `role`: required string such as user/assistant/system (the current model does not enforce a fixed allowed-value list).
- `content`: required text.
- `ts`: required timestamp.
- `version`: optimistic concurrency version.
- `version_id_col`: enables SQLAlchemy's version check for updates.

The model contains a foreign key, but the current test that explicitly verifies cascade deletion is commented out. The behavior should be treated as defined in the schema but not fully test-verified by that test.

## `Note` — `models/note.py`

Table: `notes`

- `id`: string primary key.
- `title`: required string up to 255 characters.
- `body`: required text, Python-side default empty string.
- `tags`: required JSON column containing a list of strings, Python-side default `list`.
- `created_at` and `updated_at`: required timestamps.
- `version`: integer used for optimistic concurrency.

Using `JSON` for tags keeps the current schema simple. It does not create a separate relational tag table.

## `Task` — `models/task.py`

Table: `tasks`

- `id`: string primary key.
- `title`: required title.
- `description`: required text with Python-side empty-string default.
- `status`: required string with Python-side default `"open"`.
- `priority`: required string with Python-side default `"medium"`.
- `due_at`: optional timestamp.
- `tags`: required JSON list.
- `project`: optional project name.
- `recurrence`: optional string representation; no recurrence engine is implemented here.
- `created_at`, `updated_at`: required timestamps.
- `version`: optimistic concurrency field.

The model stores recurrence information but does not itself calculate recurring tasks.

## `Event` — `models/event.py`

Table: `events`

- `id`: string primary key.
- `title`: required event title.
- `start_at`, `end_at`: required timestamps.
- `timezone`: required time-zone name/string.
- `location`: optional location.
- `attendees`: required JSON list, Python-side default `list`.
- `recurrence`: optional JSON object.
- `notes`: optional text.
- `version`: optimistic concurrency field.

The presence of a `recurrence` column does not mean recurrence rules/exceptions are already implemented. It is currently a place to store structured recurrence data.

## `Memory` — `models/memory.py`

Table: `memories`

- `id`: string primary key.
- `content`: required text.
- `metadata_`: Python attribute mapped to database column `"metadata"`. The trailing underscore avoids using the Python attribute name `metadata`, which has special meaning in SQLAlchemy declarative classes.
- `created_at`, `updated_at`: required timestamps.
- `version`: optimistic concurrency field.

## `Workflow` — `models/workflow.py`

Table: `workflows`

- `id`: string primary key.
- `name`: required name.
- `definition`: required JSON object describing a workflow.
- `status`: required string with Python-side default `"draft"`.
- `created_at`, `updated_at`: required timestamps.
- `version`: optimistic concurrency field.

The model stores workflow definitions; it does not execute workflows.

## `RecordHistory` — `models/record_history.py`

Table: `record_history`

- `id`: auto-increment integer primary key for each history row.
- `record_type`: identifies which kind of model the snapshot belongs to.
- `record_id`: identifies the original record.
- `version`: sequential snapshot number for that record.
- `snapshot`: JSON copy of the record's previous state.
- `changed_at`: timestamp of the snapshot.

Important distinction:
- The `version` on a main model is SQLAlchemy's current concurrency token.
- The `version` in `RecordHistory` identifies which historical snapshot this is for a particular record.
- They serve related but different purposes.

## `models/__init__.py`

Imports and exports all model classes. The `__all__` list defines the names exposed by wildcard imports and makes the model collection explicit.

Alembic's `env.py` imports `assistant.models` so that model modules are loaded and their tables are registered in `Base.metadata` before autogeneration.

---

# 10. Optimistic concurrency and version columns

Each main record model has a `version` column and:

```python
__mapper_args__ = {"version_id_col": version}
```

This enables SQLAlchemy's optimistic version checking.

Conceptually:
1. A session loads a record at version 1.
2. Another session also loads version 1.
3. The first session updates and commits. SQLAlchemy updates the row and advances its version.
4. The second session attempts to update using its old version.
5. The SQL update includes the old version in its condition.
6. If no row matches, SQLAlchemy detects that the record changed since it was loaded and raises `StaleDataError`.

This protects against a stale in-memory copy silently overwriting newer data.

The version field alone would only store a number. `version_id_col` is what tells SQLAlchemy to use it for ORM update checks.

Current scope/limitations:
- The uploaded code has the mapper configuration on the main models.
- The repository does not catch `StaleDataError` or translate it into an API response. That belongs in the later service/API layer.
- No dedicated two-session stale-write test was present in the uploaded tests, so the behavior should be tested before marking the concurrency deliverable verified.
- Bulk SQL updates can bypass ORM version checking if they are not designed to include version conditions.

---

# 11. Repository pattern

The repository layer provides a consistent place for database access.

The intended dependency direction is:

```text
Future service/application rules
              |
              v
         Repository
              |
              v
        AsyncSession
              |
              v
           SQLite
```

Why not put SQL queries everywhere?

- Repeated query code becomes difficult to maintain.
- Application rules become coupled to database details.
- Testing business logic becomes harder.
- Different callers may implement the same database behavior differently.

Repositories centralize the data-access operations.

## `BaseRepository`

It is generic:

```python
ModelType = TypeVar("ModelType")
class BaseRepository(Generic[ModelType]):
```

`TypeVar` and `Generic` allow the same repository implementation to work with different ORM model types while retaining useful type information.

Constructor:
- Receives an `AsyncSession`.
- Receives the model class.
- Stores both for subsequent operations.

Methods:

### `get_by_id(record_id)`

Uses `session.get(model, record_id)`. This is SQLAlchemy's primary-key lookup. It returns a model instance or `None`.

### `list_all()`

Builds `select(model)`, executes it through `session.scalars()`, and converts the result into a list.

### `create(record)`

- `session.add(record)` puts the object into the session's unit of work.
- `flush()` sends pending SQL statements to the database within the current transaction.
- Returns the record.

Why flush rather than commit? The caller may need to create several related records atomically. If each repository committed on its own, partial operations could be persisted.

### `update(record)`

Calls `flush()` so pending changes are sent to the database. SQLAlchemy tracks changes to loaded ORM objects; the caller changes attributes and then calls update/flush.

### `delete(record)`

- `session.delete(record)` marks the ORM object for deletion.
- `flush()` sends the DELETE within the current transaction.

Again, no commit is performed. The caller owns the transaction.

## Thin repositories

The following repositories inherit `BaseRepository` and supply the model type:

- `ConversationRepository`
- `EventRepository`
- `MemoryRepository`
- `MessageRepository`
- `NoteRepository`
- `TaskRepository`
- `WorkflowRepository`

Most currently add no custom methods. This gives each model a named repository type and a place to add model-specific queries later without duplicating CRUD logic.

### `MessageRepository`

Adds:

```python
get_by_conversation(conversation_id)
```

It selects messages with the matching `conversation_id` and orders by message ID. This returns the messages associated with one conversation.

### `HistoryRepository`

Adds:

```python
get_versions(record_type, record_id)
```

It selects all history rows for a particular record and orders by snapshot version.

---

# 12. Transactions: `flush`, `commit`, and `rollback`

These three operations are essential to understand.

## `flush()`

Sends pending SQL statements to the database inside the current transaction.

- It does not permanently commit the transaction.
- It can make generated primary keys available.
- It can surface database constraint errors before commit.
- The changes can still be rolled back.

## `commit()`

Commits the current transaction. The changes become durable according to SQLite's transaction behavior.

## `rollback()`

Undoes uncommitted changes in the current transaction.

### Example

```python
note = Note(...)
await repository.create(note)  # add + flush
await session.commit()         # make transaction durable
```

If something fails before commit:

```python
await session.rollback()
```

The repository deliberately does not commit automatically because transaction boundaries should be controlled by the caller/service.

---

# 13. Search — FTS5

The repository contains two search implementations:

- `db/search.py`: function-based helpers.
- `db/repositories/search_repository.py`: repository-style class.

Both use SQLite FTS5, SQLite's full-text search extension.

## Search table

The virtual table has:

- `record_type`: not indexed for text matching; identifies the kind of record.
- `record_id`: not indexed for text matching; identifies the original row.
- `title`: searchable text.
- `content`: searchable text.

`UNINDEXED` means a column is stored in the FTS table but is not part of the full-text index.

## Indexing a record

The current implementation:
1. Deletes an existing FTS row with the same record type and record ID.
2. Inserts the current title and content.

Deleting first prevents repeated calls from creating duplicate FTS rows for the same record identity.

## Searching

The query uses:

```sql
WHERE assistant_fts MATCH :query
ORDER BY rank
LIMIT :limit
```

- `MATCH` invokes FTS5 query matching.
- `rank` orders results by FTS relevance.
- `LIMIT` caps the number of returned rows.
- `snippet()` returns an excerpt with markers around matching text.

The query uses bound parameters (`:query`, `:limit`) rather than string concatenation, which avoids building SQL by directly inserting user input.

## Important current limitation

The current code provides functions to create the FTS table, index records, remove records, and search. However, the uploaded source does **not** show automatic synchronization between every Note, Task, and Message create/update/delete operation and the FTS table.

That means the existence of `SearchRepository` does not by itself guarantee that every record is indexed or kept up to date.

There are also two overlapping implementations (`db/search.py` and `SearchRepository`). This should be reviewed before extending the feature.

A test verifies that a manually indexed note can be found. It does not verify automatic indexing for all required record types or synchronization after edits/deletes.

---

# 14. History and restoration — `db/history.py`

This module implements explicit snapshots of supported records.

## `RECORD_MODELS`

A dictionary maps safe record-type strings to ORM model classes:
- conversation
- event
- memory
- message
- note
- task
- workflow

This lets restoration resolve a model from a known set rather than accepting an arbitrary class name.

## `_encode()` and `_decode()`

JSON does not natively preserve Python `datetime` objects.

`_encode()`:
- Converts a datetime to a dictionary containing its ISO string.
- Recursively encodes lists and dictionaries.
- Leaves other values unchanged.

`_decode()` reverses that representation using `datetime.fromisoformat()`.

This allows snapshots to be stored in a JSON column and later restored with datetime values.

## `record_snapshot(record)`

- Uses SQLAlchemy inspection to discover mapped columns.
- Finds primary-key column names.
- Copies mapped column values except the primary key and `version`.
- Encodes datetimes and nested values.

Why exclude primary key? A restored snapshot should update the existing record, not change its identity.

Why exclude `version`? The current concurrency version should not be rolled backward to an old snapshot version.

## `save_snapshot()`

- Queries the latest history version for the given record.
- Assigns the next number (`latest + 1`, or 1 for the first snapshot).
- Creates a `RecordHistory` row.
- Uses current UTC time for `changed_at`.
- Adds and flushes the history row.
- Returns it.

The caller still controls commit/rollback.

## `snapshot_record()`

This helper:
- Inspects the record's primary key.
- Reads the key value.
- Calls `record_snapshot()` and `save_snapshot()`.

It provides a convenient way to snapshot a live ORM record.

## `get_snapshot()`

Fetches one history row matching record type, record ID, and snapshot version. It returns the JSON snapshot or `None`.

## `restore_record()`

Restoration flow:

1. Check that `record_type` is supported by `RECORD_MODELS`.
2. Load the current record.
3. Return `None` if the record does not exist.
4. Load the requested historical snapshot.
5. Return `None` if that snapshot does not exist.
6. Save the current state as a new snapshot before overwriting it.
7. Iterate through target snapshot values.
8. Skip primary keys and version.
9. Decode values and assign them to the existing ORM object.
10. Flush the restored changes.
11. Return the updated record.

Why snapshot the current state first? Restoration itself changes data. Preserving the pre-restore state means the user can inspect/restore it later.

`restore_note()` is a compatibility wrapper for the earlier Note-specific API. It calls the generic `restore_record()` for `"note"`.

Important limitation: snapshots are explicit. SQLAlchemy does not automatically call `save_snapshot()` every time a record changes. Application/service code must arrange snapshot creation at the appropriate points.

---

# 15. History retention — `db/retention.py`

The module defines:

```python
HISTORY_RETENTION_DAYS = 365
```

This is the default history retention period.

`delete_expired_history()`:
- Accepts a session.
- Accepts an optional `now` timestamp, useful for deterministic tests.
- Accepts an optional retention period.
- Rejects retention periods below one day.
- Uses UTC now if no time is supplied.
- Calculates the cutoff.
- Deletes history rows older than the cutoff.
- Returns the number of affected rows (or zero if the driver reports no row count).

Important:
- The function only deletes `RecordHistory` rows.
- It does not automatically run on a schedule.
- It does not delete old notes, tasks, events, messages, or conversations.
- It does not itself commit; the caller owns the transaction.
- No dedicated retention test was present in the uploaded test tree.

So the helper exists, but the policy, invocation, user-facing explanation, and tests still need verification against the M2 assignment requirement.

---

# 16. Alembic migrations

Alembic tracks database schema versions separately from application package versions.

## `alembic.ini`

Important settings:
- `script_location = %(here)s/alembic`: migrations live in the `alembic` directory next to the ini file.
- `prepend_sys_path = .`: adds the project root to Python's import path for migration commands.
- `sqlalchemy.url` is a placeholder. The project's `alembic/env.py` replaces it with the configured local SQLite URL.
- The remaining sections configure Alembic's logging.

## `alembic/env.py`

This file is executed by Alembic.

- Imports settings and database helpers.
- Imports `Base`.
- Imports `assistant.models` to ensure all ORM model classes are loaded and registered.
- Reads Settings.
- Chooses `<data_dir>/assistant.db`.
- Creates the data directory if needed.
- Converts the path to an async SQLite URL.
- Sets that URL in Alembic's config.
- Sets `target_metadata = Base.metadata`, allowing Alembic to compare models with the database.

Two migration modes exist:

### Offline mode

`run_migrations_offline()` configures Alembic with the URL and metadata and emits migration SQL without opening a live connection.

### Online mode

`run_migrations_online()`:
- Creates an async engine.
- Uses `NullPool` so the migration engine does not keep a pooled set of connections.
- Opens a connection.
- Uses `run_sync()` to run Alembic's synchronous migration operations through the async connection.
- Disposes the engine afterward.

The final branch chooses offline or online mode based on Alembic's context.

## Migration 1 — `541af8a66ef6_initial_schema.py`

This is the initial schema revision.

- `revision` is this migration's identifier.
- `down_revision = None` means it is the first migration.
- `upgrade()` creates the tables for conversations, events, memories, notes, record history, tasks, workflows, and messages.
- It creates the history lookup index.
- It creates an index on `messages.conversation_id`.
- `downgrade()` reverses those operations by dropping indexes and tables.

A downgrade is destructive: dropping a table removes its data. It is useful for controlled development rollback, but must not be run casually against valuable user data.

## Migration 2 — `62336b91add7_initial_schema2.py`

- `revision` identifies the second migration.
- `down_revision` points to the initial migration.
- `upgrade()` adds `version` columns to the main record tables.
- `downgrade()` drops those columns.

The uploaded migration currently has `server_default="1"` for conversations, events, memories, messages, and notes, but **does not set a server default for tasks and workflows**. If those tables already contain rows when this migration runs, adding a non-nullable column without a default may fail on SQLite or require a batch migration strategy. This should be corrected/reviewed before relying on this migration against a populated earlier database.

The uploaded SQLite database reports its Alembic version as `62336b91add7`, so that particular included database has been upgraded to the current head.

## Common commands

Run from the project root with the virtual environment active:

```powershell
alembic current
alembic history
alembic upgrade head
alembic downgrade -1
```

- `current`: reports the revision applied to the configured database.
- `history`: lists migration revisions.
- `upgrade head`: applies all pending migrations.
- `downgrade -1`: moves back one revision. Use only against a disposable/test database unless you have a verified backup and understand the data impact.

To generate a migration after changing models:

```powershell
alembic revision --autogenerate -m "describe the schema change"
```

Autogeneration is a draft, not a final answer. Always inspect the migration before applying it.

---

# 17. Tests — what currently exists

The tests are part of the implementation contract. A feature is not fully verified merely because its source file exists.

## `tests/db/conftest.py`

Defines an async `session` fixture.

- Creates an async SQLite in-memory database using `sqlite+aiosqlite:///:memory:`.
- Registers a connection listener that enables SQLite foreign-key enforcement.
- Creates tables from `Base.metadata` for the test.
- Builds an async session factory with `expire_on_commit=False`.
- Yields one session to the test.
- Disposes the engine after the test.

Why in-memory? It isolates test records from the real application database and keeps tests fast.

The fixture uses `Base.metadata.create_all()` for an isolated test database. This is appropriate for this test fixture; it is **not** a replacement for Alembic migrations in normal application setup.

## `test_note_repository.py`

### `test_note_crud`

Tests:
- Create a Note through `NoteRepository`.
- Commit.
- Fetch it by ID.
- Change its title.
- Update/flush and commit.
- Verify the changed title.
- Delete it.
- Commit.
- Verify it no longer exists.

This exercises the basic repository CRUD path for notes.

### `test_note_history_snapshots`

Creates two snapshots for one note identity and checks:
- First version is 1.
- Second version is 2.
- Fetching version 1 returns the original content.

### `test_restore_note_snapshot`

Creates a note, saves an original snapshot, restores version 1, and checks that title and body revert to the original values.

## `test_search.py`

Creates the FTS index, manually indexes one note, commits, searches for `"SQLite"`, and checks that the matching record is returned.

This verifies the manual indexing/search path. It does not verify automatic synchronization for notes, tasks, and messages.

## `test_transactions.py`

### Rollback test

Adds a note, flushes it, rolls back, and verifies that the row cannot be found.

This demonstrates that flush is not the same as commit.

### Commit persistence test

Creates and commits a note in one session, opens another session on the same engine, and verifies the row is visible there.

### File-backed persistence test

Uses pytest's `tmp_path` to create a temporary database file, writes a note, closes the first session, opens another session, and checks the note remains.

The test uses a temporary file, not the application's real database.

A conversation-cascade test is present but commented out. Because it is commented out, pytest does not execute it.

## `tests/integration/test_m1.py`

Creates temporary settings, configures logging and RunTracker to use the same temporary data directory, tracks a run, and verifies that:
- The log entry and run record share the same run ID.
- The run is marked completed.
- The cost is retained.

## `tests/test_config.py`

Covers:
- Default settings.
- Explicit override precedence.
- Environment variable precedence.
- Invalid environment rejection.
- Unknown override rejection.
- Path expansion.
- TOML/environment precedence.
- Invalid TOML.
- Boolean parsing.
- Runtime-safe reload.
- Restart-required reload rejection.
- Missing TOML file.
- Unknown TOML keys.
- Invalid boolean strings.
- Atomic behavior when a restart-required setting changes.

## `tests/test_logging_setup.py`

Covers:
- JSON log output.
- Sensitive-value redaction for a tested pattern.
- Inclusion of a run ID.

## `tests/test_observability.py`

Covers:
- Successful run recording.
- Failed run recording and exception propagation.
- Finish timestamps.
- Unique run IDs.

## `tests/unit/test_db.py`

Covers:
- SQLite URL creation.
- Preservation of an existing async SQLite URL.
- Foreign-key PRAGMA.
- Busy-timeout PRAGMA.
- Session factory usability.

## Running tests

Install the development extras first:

```powershell
pip install -e ".[dev]"
pytest
```

Run a focused file:

```powershell
pytest tests/db/test_note_repository.py -v
pytest tests/db/test_transactions.py -v
pytest tests/test_config.py -v
```

The uploaded test environment could not be executed during this guide preparation because `aiosqlite` was not installed in that environment. Run these commands in the project's own virtual environment to establish the current result.

---

# 18. Important design decisions and why they exist

## Decision 1: SQLite rather than a server database

The assignment requires local-first SQLite. It avoids a separate database service and keeps data on the user's machine.

## Decision 2: Async SQLAlchemy

The code uses `sqlite+aiosqlite` and `AsyncSession`. This provides an async database API that can be integrated into later async application code.

Async does not automatically make SQLite writes parallel. SQLite still has its own write-locking/concurrency characteristics.

## Decision 3: One declarative Base

All ORM models inherit from the same Base so metadata can be collected centrally and Alembic can discover the full schema.

## Decision 4: Alembic owns schema changes

Engine construction does not create tables. Migrations provide a history of schema changes and a controlled upgrade path.

## Decision 5: Repositories do not commit

Repositories flush but leave commit/rollback to their caller. This lets a higher-level operation combine multiple repository calls into one transaction.

## Decision 6: Thin model-specific repositories

A shared generic base avoids repeating CRUD methods. Thin child repositories provide a named extension point for model-specific queries.

## Decision 7: Optimistic concurrency

Version columns and `version_id_col` detect stale ORM updates without holding long-lived locks. This fits a local assistant where multiple callers may edit the same record.

## Decision 8: Explicit history snapshots

Snapshots are stored as JSON and can be restored. Explicit snapshot calls make it clear when history is created, but the application must remember to call them at the right points.

## Decision 9: FTS5 for local search

SQLite FTS5 provides full-text search without an external search service. The current implementation is manual; synchronization with every relevant record mutation remains to be verified/implemented.

## Decision 10: Settings precedence

Defaults, TOML, environment variables, and explicit overrides support development and deployment flexibility. Higher-priority sources override lower-priority ones.

## Decision 11: Immutable Settings and controlled reload

Frozen settings avoid uncontrolled mutation. SettingsManager allows only selected settings to change at runtime and rejects restart-required changes atomically.

## Decision 12: JSON logs and JSONL run records

Structured logs and run records are machine-readable and easy to inspect. A run ID connects logs with the corresponding unit of work.

## Decision 13: Temporary test databases

Tests use in-memory SQLite or pytest temporary paths to avoid changing real user data.

---

# 19. Current implementation status and items to verify

This section is deliberately conservative. "Needs verification" does not mean the feature is absent; it means the uploaded code alone does not prove the full assignment requirement is satisfied.

| Area | What the uploaded repository shows | Status to use |
|---|---|---|
| Settings from multiple sources | Defaults, TOML, environment, overrides, validation | Implemented; run tests |
| Runtime-safe settings reload | SettingsManager with mutable/restart-required groups | Implemented; run tests |
| Structured logging | JSON formatter, rotating file handler, redaction filter | Implemented; run tests |
| Run observability | RunTracker with IDs, timestamps, duration, status, cost | Implemented; run tests |
| SQLite async engine | Async engine, foreign-key PRAGMA, busy timeout | Implemented; run tests |
| Models | Eight model classes | Implemented; inspect against PDF |
| Alembic migrations | Two revisions; included DB at revision 62336b91add7 | Implemented; migration needs review |
| Generic repository CRUD | BaseRepository plus thin repositories | Implemented; tests cover Note CRUD specifically |
| Search | FTS5 helpers and SearchRepository | Implemented manually; synchronization needs verification |
| History | Snapshot, lookup, generic restore | Implemented; broader coverage needs verification |
| Concurrency | Version columns and mapper versioning | Implemented in models; two-session conflict test needed |
| Retention | 365-day history deletion helper | Helper exists; policy, invocation, and tests need verification |
| Relationships/deletion | Message-to-Conversation FK with CASCADE | Defined; cascade test is commented out |
| One-page M1/M2 milestone plans | Not established by source tree shown here | Locate/check separately |
| FastAPI service/API | No service or router modules in uploaded source tree | Not present in this archive |
| Background job queue | No queue/job modules in uploaded source tree | Not present in this archive |

## Specific migration review note

In `62336b91add7_initial_schema2.py`, the `version` additions for `tasks` and `workflows` do not have `server_default="1"`, unlike the other tables. This is a potential issue for a populated pre-existing database. Review and correct the migration safely before treating it as robust for existing data.

## Specific search review note

The repository has both `db/search.py` and `SearchRepository`. Search indexing is invoked explicitly. The current tests do not demonstrate that updates/deletes to all Notes, Tasks, and Messages keep the FTS table synchronized.

## Specific history review note

`save_snapshot()` is explicit. The repository does not automatically save snapshots on every update. The higher-level application code must call snapshot functions when a historical state needs to be preserved.

---

# 20. Useful PowerShell commands

Run commands from `C:\learn` unless stated otherwise.

## Activate environment

```powershell
.venv\Scripts\Activate.ps1
```

## Check Python

```powershell
python --version
python -m pip --version
```

## Install project and test dependencies

```powershell
pip install -e ".[dev]"
```

## Run all tests

```powershell
pytest
```

## Run tests with verbose output

```powershell
pytest -v
```

## Run one test module

```powershell
pytest tests/db/test_transactions.py -v
```

## Check migration state

```powershell
alembic current
alembic history
```

## Apply migrations

```powershell
alembic upgrade head
```

## Generate a migration after model changes

```powershell
alembic revision --autogenerate -m "describe change"
```

Always review the generated file before applying it.

## Inspect the project tree

```powershell
tree /F /A
```

---

# 21. What is not implemented yet

Based on the uploaded archive, do not describe these as completed:

- M3 service layer for calendar, tasks, notes, and files.
- M3 FastAPI local API and routes.
- M3 API token protection.
- M3 workspace/folder access-boundary enforcement.
- M3 safe idempotent writes at the API level.
- M3 recurring event exception handling.
- M3 API rate and request-size limits.
- M3 event hooks and request-level API observability.
- M4 streaming output and client cancellation.
- M4 persistent background-job queue.
- M4 retry/backoff and work limiter.
- M4 scheduled jobs and missed-job policy.
- M4 resumable upload/import processing.
- M4 live progress feed.
- M4 cache invalidation.

Some underlying data fields or foundation components exist, but that is not the same as implementing the complete milestone behavior.

---

# 22. How to explain the architecture to an evaluator

A concise explanation:

"The project uses a local SQLite database accessed through SQLAlchemy's asynchronous engine and sessions. SQLAlchemy models define the records. Alembic owns schema evolution. Repositories encapsulate database access and leave transaction commits to the caller, so higher-level operations can control transaction boundaries. The models use SQLAlchemy version columns for optimistic concurrency. A separate history module stores JSON snapshots and supports restoring previous states. SQLite FTS5 provides a local full-text search index. Configuration is loaded with a defined precedence and validated centrally. Structured logs and run records provide local observability. Tests use isolated SQLite databases or temporary directories so they do not touch real user data."

If asked why the project is layered:

"The purpose is separation of responsibility. Database models describe persistence, repositories perform data access, and later service classes will contain application rules. That way, an API route or an agent can call the same service operation without duplicating business logic."

If asked why repositories do not commit:

"Commit is a transaction boundary. If every repository committed independently, an operation involving multiple records could partially succeed. The caller controls the complete transaction and can commit or roll back as one unit."

If asked what optimistic concurrency does:

"Each record has a version column configured as SQLAlchemy's version_id_col. SQLAlchemy checks that the row still has the version originally loaded when an update is issued. A stale update affects no matching row and SQLAlchemy raises StaleDataError instead of silently overwriting newer data."

---

# 23. Final study checklist

Use this checklist to make sure you can explain the project without relying on notes:

- [ ] Explain the overall project and current milestone scope.
- [ ] Explain the `src` layout and Python package installation.
- [ ] Explain configuration precedence.
- [ ] Explain which settings can reload and which require restart.
- [ ] Explain structured logging and secret redaction.
- [ ] Explain RunTracker, run IDs, and monotonic duration measurement.
- [ ] Explain SQLAlchemy Base and model metadata.
- [ ] Explain engine versus session.
- [ ] Explain why SQLite PRAGMAs are configured on each connection.
- [ ] Explain every model and its important columns.
- [ ] Explain foreign keys and cascade deletion.
- [ ] Explain Alembic revisions and migration upgrade/downgrade.
- [ ] Explain repository pattern and BaseRepository.
- [ ] Explain `add`, `flush`, `commit`, and `rollback`.
- [ ] Explain FTS5 and the current manual indexing limitation.
- [ ] Explain history snapshots and restoration.
- [ ] Explain the two different meanings of `version`.
- [ ] Explain optimistic concurrency and `StaleDataError`.
- [ ] Explain retention behavior and its current limitations.
- [ ] Explain how tests isolate their databases.
- [ ] Run the complete test suite in the project environment.
- [ ] Verify every M1/M2 item against the original assignment PDF.

**Do not mark a checklist item complete simply because you have read this guide. Demonstrate it from the code or tests.**
