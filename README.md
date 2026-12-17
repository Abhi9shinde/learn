# Local Desktop Assistant — Backend

A local-first personal assistant backend built with **Python, FastAPI, SQLite, SQLAlchemy, and LangChain/LangGraph**.

The application provides APIs for managing tasks, events, notes, conversations, and files. It also supports LLM-powered assistants, configurable model providers, usage tracking, and background job processing.

The application is designed to run locally. User data is stored on the machine rather than being sent to a third-party database or cloud storage service.

---

## Features

### Core application

- Local SQLite database for persistent application data.
- Async database access using SQLAlchemy.
- Database schema management using Alembic migrations.
- Configurable settings through TOML files and environment variables.
- Bearer-token authentication for protected API endpoints.
- Request validation, error handling, and rate limiting.
- Structured application logging and request observability.

### Data management

- Create, retrieve, update, and delete tasks.
- Manage calendar events, including timezone-aware dates.
- Create and manage notes.
- Version history and restoration for supported records.
- Local file access restricted to configured permitted folders.

### Background jobs

- Persistent background job processing.
- Configurable worker concurrency.
- Job progress tracking.
- Retry handling for recoverable failures.
- Job cancellation and recovery after application restarts.
- Live progress updates through Server-Sent Events (SSE).

### LLM-powered assistants

- Centralized LLM gateway for model requests.
- LangChain integration with supported providers.
- LangGraph-based assistant execution.
- General, personalized, calendar, and task assistant profiles.
- Tool calling through existing task and calendar services.
- Configurable model selection, retries, timeouts, and fallback order.
- Token usage and cost tracking.

---

## Technology Stack

| Area                  | Technology     |
| --------------------- | -------------- |
| Language              | Python 3.12+   |
| API framework         | FastAPI        |
| Database              | SQLite         |
| ORM                   | SQLAlchemy 2.x |
| Migrations            | Alembic        |
| Validation            | Pydantic       |
| Async database driver | aiosqlite      |
| LLM integration       | LangChain      |
| Agent orchestration   | LangGraph      |
| API server            | Uvicorn        |
| Testing               | Pytest         |

---

## Prerequisites

Install the following before setting up the project:

1. **Python 3.12 or newer**
2. **Git**
3. An internet connection for the initial dependency installation and external LLM API requests.

Check your Python installation:

```bash
python --version
```

Check Git:

```bash
git --version
```

---

## Installation

### 1. Clone the repository

```bash
git clone <REPOSITORY_URL>
```

Move into the project directory:

```bash
cd <PROJECT_DIRECTORY>
```

### 2. Create a virtual environment

```bash
python -m venv .venv
```

Activate it.

**Windows — PowerShell:**

```powershell
.venv\Scripts\Activate.ps1
```

**Windows — Command Prompt:**

```cmd
.venv\Scripts\activate.bat
```

**Linux / macOS:**

```bash
source .venv/bin/activate
```

### 3. Install dependencies

Install the project and its development dependencies:

```bash
python -m pip install --upgrade pip
pip install -e ".[dev]"
```

This installs the dependencies declared in `pyproject.toml`, including the packages required for running the API and executing tests.

---

## Configuration

The application supports configuration through:

- Built-in defaults
- A TOML configuration file
- A project-root `.env` file
- Process environment variables
- Explicit runtime overrides

Higher-priority sources override lower-priority sources.

### 1. Create the environment file

Copy the example environment file:

**Windows PowerShell:**

```powershell
Copy-Item .env.example .env
```

**Linux / macOS:**

```bash
cp .env.example .env
```

### 2. Configure the application

Open `.env` and configure the required values:

```env
ASSISTANT_APP_NAME=Local Assistant
ASSISTANT_ENVIRONMENT=development

# Local application data directory
ASSISTANT_DATA_DIR=~/.local-assistant

# Logging
ASSISTANT_LOG_LEVEL=INFO
ASSISTANT_OBSERVABILITY_ENABLED=true

# API authentication
ASSISTANT_API_TOKEN=replace-with-a-secure-token

# Directories the assistant is allowed to access
ASSISTANT_PERMITTED_FOLDERS=

# API server
ASSISTANT_HOST=127.0.0.1
ASSISTANT_PORT=8000

# Request protection
ASSISTANT_RATE_LIMIT_REQUESTS=60
ASSISTANT_RATE_LIMIT_WINDOW_SECONDS=60
ASSISTANT_MAX_REQUEST_BYTES=1048576

# Background worker
ASSISTANT_JOB_WORKER_CONCURRENCY=2

# LLM provider credentials
ANTHROPIC_API_KEY=
OPENAI_API_KEY=
```

The LLM provider credentials are optional unless you intend to use the corresponding provider. Keep API keys in environment variables or the local `.env` file. Never commit real credentials to Git.

Generate a secure API token using Python:

```bash
python -c "import secrets; print(secrets.token_urlsafe(32))"
```

Copy the generated value into `ASSISTANT_API_TOKEN`.

### 3. Configure permitted folders

The assistant can only access files inside the directories explicitly allowed by the configuration.

For example, on Windows:

```env
ASSISTANT_PERMITTED_FOLDERS=C:\Users\YourUser\Documents;C:\Users\YourUser\Desktop
```

On Linux/macOS, use the operating system's path separator:

```env
ASSISTANT_PERMITTED_FOLDERS=/home/user/Documents:/home/user/Desktop
```

Leave this setting empty if no additional folders should be permitted.

### 4. Optional TOML configuration

You can also configure application settings through a TOML file.

Copy the example:

```bash
# Windows PowerShell
Copy-Item config.example.toml config.toml
```

Edit `config.toml` as needed.

Environment variables take precedence over TOML values.

---

## Database Setup

The application uses SQLite for local persistence.

The database file is created inside the configured application data directory:

```text
~/.local-assistant/assistant.db
```

The actual location depends on `ASSISTANT_DATA_DIR`.

Apply all database migrations from the project root:

```bash
python -m alembic upgrade head
```

This creates or updates the database schema to the latest migration.

To check the current migration version:

```bash
python -m alembic current
```

You do not need to install or run a separate database server.

---

## Running the Application

Start the FastAPI application from the project root:

```bash
python -m uvicorn assistant.api.app:create_app --factory --host 127.0.0.1 --port 8000
```

If your configuration uses a different host or port, adjust the command accordingly.

Once the application starts, open:

- **Swagger UI:** http://127.0.0.1:8000/docs
- **ReDoc:** http://127.0.0.1:8000/redoc
- **Health check:** http://127.0.0.1:8000/api/v1/health

The background job worker starts and stops with the application lifecycle. A separate worker process is not required.

---

## API Authentication

Protected endpoints require a Bearer token.

In Swagger UI:

1. Open `/docs`.
2. Click **Authorize**.
3. Enter the configured API token.
4. Authorize the session.

For direct HTTP requests, include the header:

```http
Authorization: Bearer YOUR_ASSISTANT_API_TOKEN
```

The health endpoint can be used to verify that the API is responding.

---

## API Overview

All API endpoints are versioned under `/api/v1`.

| Resource   | Endpoint      | Description                        |
| ---------- | ------------- | ---------------------------------- |
| Health     | `GET /health` | Check application status           |
| Tasks      | `/tasks`      | Manage tasks                       |
| Events     | `/events`     | Manage calendar events             |
| Notes      | `/notes`      | Manage notes                       |
| Files      | `/files`      | Access permitted local files       |
| History    | `/history`    | View and restore record versions   |
| Jobs       | `/jobs`       | Submit and monitor background jobs |
| LLM models | `/llm/models` | Manage configured LLM models       |
| LLM chat   | `/llm/chat`   | Interact with assistant profiles   |
| LLM usage  | `/llm/usage`  | Inspect token usage and costs      |

For complete request and response schemas, use the interactive Swagger documentation at `/docs`.

Protected endpoints require authentication.

---

## LLM Configuration

The LLM gateway centralizes model requests and handles provider communication, retries, fallback attempts, token usage, and cost calculation.

Provider credentials are read from environment variables:

| Provider  | Environment variable |
| --------- | -------------------- |
| Anthropic | `ANTHROPIC_API_KEY`  |
| OpenAI    | `OPENAI_API_KEY`     |

Configure available providers and models through the LLM model management API.

Model configuration includes:

- Provider and model name.
- Enabled or disabled status.
- Default model selection.
- Input and output pricing.
- Request timeout.
- Retry configuration.
- Fallback priority.

Only providers implemented by the gateway can be used.

### Assistant profiles

The chat endpoint supports the following assistant types:

| Assistant      | Purpose                       |
| -------------- | ----------------------------- |
| `general`      | General-purpose conversations |
| `personalized` | Context-aware conversations   |
| `calendar`     | Calendar and event management |
| `task`         | Task management               |

Calendar and task operations use the application's existing service layer.

---

## Running Tests

Make sure the virtual environment is active and development dependencies are installed.

Run the complete test suite:

```bash
python -m pytest
```

Run tests with verbose output:

```bash
python -m pytest -v
```

Run tests with coverage:

```bash
python -m pytest --cov=assistant --cov-report=term-missing
```

Tests are configured to be discovered from the `tests/` directory.

---

## Project Structure

```text
.
├── alembic/
│   ├── versions/
│   └── env.py
│
├── src/
│   └── assistant/
│       ├── api/
│       │   ├── routers/
│       │   ├── dependencies.py
│       │   ├── middleware.py
│       │   └── app.py
│       │
│       ├── db/
│       │   ├── repositories/
│       │   ├── base.py
│       │   ├── engine.py
│       │   └── session.py
│       │
│       ├── models/
│       ├── schemas/
│       ├── services/
│       └── config.py
│
├── tests/
│   ├── api/
│   ├── db/
│   └── ...
│
├── .env.example
├── config.example.toml
├── alembic.ini
├── pyproject.toml
└── README.md
```

The structure above shows the main application areas. Additional modules may exist as the project evolves.

---

## Data and Security

- Application data is stored locally in SQLite.
- File access is restricted to configured permitted folders.
- API credentials and provider keys should be kept outside source control.
- The `.env` file must not be committed.
- The `.env.example` file contains configuration placeholders only.
- API responses and application logs should not expose secret credentials.
- Database migrations should be applied before starting a newly cloned or updated installation.

The application binds to `127.0.0.1` by default, keeping the API accessible only from the local machine.

---

## Troubleshooting

### Python version is incorrect

Check the active interpreter:

```bash
python --version
```

Make sure the virtual environment was created using Python 3.12 or newer.

### Dependencies are missing

Activate the virtual environment and reinstall:

```bash
pip install -e ".[dev]"
```

### Database or migration errors

Run migrations again:

```bash
python -m alembic upgrade head
```

### API authentication fails

Check that `ASSISTANT_API_TOKEN` is configured and that the Bearer token in the request matches it.

### LLM requests fail

Verify that:

1. The required provider API key is configured.
2. The provider/model is enabled.
3. A default model is configured, or an explicit model is selected.
4. The machine has internet access for the provider request.

### Port is already in use

Change `ASSISTANT_PORT` or select another port when starting Uvicorn.

---

## Development Notes

- Run commands from the project root unless otherwise specified.
- Keep dependencies declared in `pyproject.toml`.
- Use Alembic migrations for database schema changes.
- Keep secrets out of source control.
- Add automated tests when introducing or changing functionality.
- Prefer the existing service and repository layers instead of accessing database models directly from API routes.

---

## License

Add the applicable project license here before distributing the repository.
