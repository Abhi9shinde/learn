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

This project is under active development. The persistence and data-access layer is being developed as part of the assistant's foundation. Application-level assistant functionality will be documented as it becomes available.
