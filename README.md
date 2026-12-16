# Personal Assistant

A Python-based personal assistant project with a persistent data layer for managing conversations, messages, tasks, notes, events, workflows, and memories.

## Features

- SQLite-based persistent storage.
- Asynchronous database access using SQLAlchemy.
- Database schema management and migrations using Alembic.
- Repository pattern for separating data-access logic from application logic.
- Version tracking for concurrent updates.
- Record history for storing and restoring previous states.
- Full-text search across supported records.

## Tech Stack

- Python 3.12+
- SQLAlchemy (async)
- SQLite
- Alembic
- pytest
- pytest-asyncio

## Prerequisites

Before getting started, install:

- Python 3.12 or later
- Git

## Installation

### 1. Clone the repository

```bash
git clone <YOUR_GITHUB_REPOSITORY_URL>
cd learn
```

### 2. Create a virtual environment

**Windows (PowerShell):**

```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1
```

**macOS / Linux:**

```bash
python3 -m venv .venv
source .venv/bin/activate
```

### 3. Install dependencies

```bash
pip install -e .
```

### 4. Initialize the database

Apply the database migrations:

```bash
alembic upgrade head
```

The database schema will be created and updated to the latest migration.

## Running Tests

Run the test suite using:

```bash
pytest
```

To run a specific test:

```bash
pytest tests/db/test_note_repository.py -v
```

## Project Structure

```text
learn/
├── alembic/
│   └── versions/
├── src/
│   └── assistant/
│       ├── db/
│       │   ├── repositories/
│       │   ├── base.py
│       │   ├── engine.py
│       │   └── session.py
│       └── models/
├── tests/
├── alembic.ini
├── pyproject.toml
└── README.md
```

## Database

The project uses SQLite for persistent local storage.

The database stores:

- Conversations and messages
- Tasks and events
- Notes and memories
- Workflows
- Record history

Alembic manages schema changes through versioned migrations.

To apply new migrations:

```bash
alembic upgrade head
```

To inspect the current migration:

```bash
alembic current
```

## Development

Activate the virtual environment before running project commands.

When changing database models:

1. Update the relevant SQLAlchemy model.
2. Generate a migration:

   ```bash
   alembic revision --autogenerate -m "describe your change"
   ```

3. Review the generated migration.
4. Apply it:

   ```bash
   alembic upgrade head
   ```

## Security and Data

- Do not commit local database files containing user data.
- Do not commit `.env` files or secrets.
- Tests should use isolated test databases and must not modify real user data.

## Project Status

M1 (foundation), M2 (data layer), and M3 (services and local API) are implemented.

## M3 Local API

Start the API with:

```powershell
.venv\Scripts\python.exe -m uvicorn assistant.api.app:create_app --factory --host 127.0.0.1 --port 8000
```

Open Swagger UI at `http://127.0.0.1:8000/docs`.

The application automatically loads settings from the project-root `.env` file
when no process environment mapping is explicitly supplied. Create or edit that
file locally, and never commit it:

```dotenv
ASSISTANT_API_TOKEN=replace-with-a-local-secret
ASSISTANT_PERMITTED_FOLDERS=C:\Users\You\Documents
```

Process environment variables take precedence over `.env` values. If you have
changed `.env`, restart the API so it reads the new settings.

Send protected requests with:

```text
Authorization: Bearer replace-with-a-local-secret
```

M3 provides versioned `/api/v1/` endpoints for tasks, notes, calendar events, recurring event occurrences, and permitted file operations.

Use `X-Request-ID` to correlate an API request with structured logs. Write endpoints accept `Idempotency-Key` to safely repeat a request.

See [docs/m3_implementation.md](docs/m3_implementation.md) for implementation decisions, assumptions, test coverage, and remaining limitations.
