# Project Study Guide --- Local Assistant Backend

> **Purpose:** Use this file as the working agreement and navigation
> plan for studying this codebase with ChatGPT. The goal is to
> understand the existing implementation well enough to explain, debug,
> and defend it in a technical discussion --- without turning every
> session into a long tutorial.

## 1. What I want to achieve

I want to understand the project that I have implemented, not merely
read code or memorize definitions.

For every important part, help me understand:

-   **What it is:** the responsibility of the file, class, function, or
    module.
-   **Why it exists:** the problem it solves and why the project needs
    it.
-   **How it works:** the execution flow, inputs, outputs, database
    interactions, and dependencies.
-   **Why it was designed this way:** the business/engineering decision,
    alternatives, and trade-offs.
-   **How it connects:** which other files call it, depend on it, or use
    its output.
-   **How to explain it:** a short, interview/evaluator-ready
    explanation in my own words.

I have limited time. Be concise, but do not skip the reasoning that
makes the implementation understandable.

## 2. How ChatGPT should teach me

Follow this approach throughout the study sessions:

1.  **Use the latest ZIP/repository as the source of truth.** Inspect
    the actual files before explaining them. Do not assume that an
    earlier version or previous conversation description matches the
    current code.
2.  **Navigate in execution order.** Start with how the application
    starts and follow a real request through the layers. Do not jump
    randomly between files.
3.  **Explain one logical unit at a time.** Prefer a file, class, or
    related group of functions per step. Avoid overwhelming me with the
    whole repository at once.
4.  **Explain code function-by-function.** For each important function,
    cover its purpose, parameters, return value, important statements,
    side effects, and caller.
5.  **Use line-by-line explanation selectively.** Explain every
    meaningful line in complex or unfamiliar code. Group obvious
    imports, repetitive declarations, and straightforward syntax instead
    of spending time on them.
6.  **Explain business decisions explicitly.** Tell me why we use a
    router/service/repository split, why a transaction or migration is
    needed, why a particular validation exists, and what could go wrong
    without it.
7.  **Trace real data.** Show how a request becomes a schema object,
    reaches a service, interacts with a repository/model, commits to the
    database, and becomes an API response.
8.  **Use small examples.** When useful, show a realistic input and
    trace what happens to it.
9.  **Do not invent requirements.** Separate what the assignment
    explicitly requires, what the code currently implements, and what is
    merely a design choice or possible improvement.
10. **Do not rewrite working code unnecessarily.** This is a learning
    exercise, not a refactoring exercise. If a defect is found, explain
    it and propose the smallest safe correction.
11. **Ask me short check questions occasionally.** One or two questions
    are enough to verify that I understand the concept. Correct
    misunderstandings directly.
12. **Keep a progress record.** At the end of each study session,
    provide a short list of files/topics completed and the next exact
    file/function to study.

### Preferred explanation format

For each file or logical unit, use:

-   **Purpose**
-   **Why this file exists**
-   **Where it fits in the architecture**
-   **Function/class walkthrough**
-   **Execution flow**
-   **Important design decisions and trade-offs**
-   **What I should be able to explain to an evaluator**
-   **Next file to open**

Keep explanations focused. Avoid lengthy generic definitions unless I
need them to understand the code.

## 3. Start with the architecture, not individual syntax

First build a high-level picture of the application:

``` text
Client / Swagger
      |
      v
FastAPI application
      |
      v
Middleware / authentication / validation
      |
      v
API router
      |
      v
Pydantic schema
      |
      v
Service layer
      |
      v
Repository / SQLAlchemy model
      |
      v
SQLite database
```

Not every request uses every layer. For example, some routes may call
services that encapsulate repository work, while the LLM flow has its
own orchestration and provider gateway.

For each feature, identify the **actual** flow from the source code
instead of assuming the diagram applies exactly.

## 4. Suggested study order

Study in this order so each concept builds on the previous one.

### Phase A --- Application foundation

1.  `pyproject.toml` --- package metadata, Python requirement,
    dependencies, optional development dependencies, and pytest
    configuration.
2.  `src/assistant/config.py` --- settings, configuration sources,
    precedence, validation, and environment variables.
3.  `src/assistant/api/app.py` --- application factory, dependency
    wiring, middleware, exception handlers, routers, lifespan, database
    engine, and worker startup/shutdown.
4.  `src/assistant/api/dependencies.py` --- database session dependency
    and authentication dependency.
5.  `src/assistant/api/middleware.py` --- request protection and request
    lifecycle.
6.  `src/assistant/api/errors.py` --- consistent API error responses.
7.  `src/assistant/db/engine.py` and `src/assistant/db/session.py` ---
    engine and async session creation.
8.  `src/assistant/db/base.py` --- SQLAlchemy declarative base and model
    metadata.
9.  `src/assistant/models/__init__.py` --- model registration and why
    Alembic needs model metadata.
10. `alembic/env.py`, `alembic.ini`, and migration files --- how schema
    changes are detected/applied and how migration history is chained.

### Phase B --- Understand one complete CRUD feature

Use Tasks or Events as the first vertical slice. Trace:

1.  `src/assistant/api/routers/tasks.py` or `events.py`
2.  The corresponding file in `src/assistant/schemas/`
3.  `src/assistant/services/task_service.py` or `event_service.py`
4.  The corresponding repository in `src/assistant/db/repositories/`
5.  The corresponding model in `src/assistant/models/`
6.  Relevant tests under `tests/`

Understand validation, business rules, transactions, commits, version
checks, error handling, and response shaping.

Then compare the second feature to see which patterns are shared and
which are domain-specific.

### Phase C --- Cross-cutting data features

Study:

-   `src/assistant/services/hooks.py` --- service hooks and lifecycle
    behavior.
-   `src/assistant/db/history.py`,
    `src/assistant/services/history_service.py`, and history
    router/repository/model --- version snapshots and restoration.
-   `src/assistant/db/search.py`,
    `src/assistant/db/repositories/search_repository.py` --- search
    behavior.
-   `src/assistant/db/retention.py` --- retention and cleanup behavior.
-   `src/assistant/services/access.py` and `file_service.py`, plus
    `files.py` router --- permitted-folder boundary and safe file
    access.
-   `src/assistant/api/idempotency.py`,
    `src/assistant/db/repositories/idempotency_repository.py`, and
    `models/idempotency.py` --- duplicate request protection and
    idempotency semantics.

### Phase D --- Background jobs

Study in execution order:

1.  `models/job.py`
2.  `schemas/jobs.py`
3.  `db/repositories/job_repository.py`
4.  `services/job_service.py`
5.  `services/job_worker.py`
6.  `api/routers/jobs.py`
7.  Application lifespan wiring in `api/app.py`
8.  `tests/db/test_jobs.py` and relevant API tests

Understand job states, atomic claiming, concurrency limits, retries,
cancellation, restart recovery, checkpoints, progress, and SSE. Be clear
about the difference between a job definition and a job execution
record.

### Phase E --- LLM and agent architecture

This is a major area; trace one chat request end-to-end:

1.  `models/conversation.py` and `models/message.py`
2.  `models/llm_model.py` and `models/llm_usage.py`
3.  `schemas/llm.py`
4.  `services/assistant_profiles.py`
5.  `services/llm_config_service.py`
6.  `api/routers/llm.py`
7.  `services/llm_gateway.py`
8.  `services/assistant_tools.py`
9.  The actual LangGraph module imported by the chat router
10. `api/routers/llm_chat.py`
11. `api/routers/llm_usage.py`
12. Relevant tests

Understand these concepts in the context of this implementation:

-   Why all model calls should pass through one gateway.
-   How provider/model configuration is stored and selected.
-   How API keys are obtained without being stored in the database.
-   How retries, timeouts, and fallback selection work.
-   How LangChain messages and tool calls are represented.
-   How LangGraph routes between the LLM and tool execution.
-   Why task/calendar tools call existing services instead of directly
    manipulating database tables.
-   How conversation history is loaded and persisted.
-   How token usage and cost are calculated and recorded, including
    multiple attempts/tool cycles.
-   What happens when every model attempt fails.

Do not assume a provider is supported just because a key exists in
`.env`. Verify the actual gateway implementation.

### Phase F --- Tests and end-to-end understanding

1.  Read `tests/db/conftest.py` to understand test database/session
    setup.
2.  Read tests alongside the implementation they exercise.
3.  Identify unit, integration, API, database, migration, and
    concurrency tests.
4.  Run the suite and understand failures rather than simply trying
    random fixes.
5.  Trace a few real API requests through Swagger or an HTTP client.

For each important feature, be able to describe one successful path and
one failure path.

## 5. Questions to answer for every important function

When we inspect a function, answer the relevant questions:

-   Who calls it?
-   What arguments does it receive, and where do they come from?
-   What does it return?
-   Does it read or modify the database?
-   Does it commit, flush, refresh, or roll back?
-   Can it raise an exception? Who handles it?
-   Is it async? If so, what is being awaited and why?
-   Does it call another service or external provider?
-   What invariant or business rule does it protect?
-   What would break if we removed it?

For database code, specifically distinguish:

-   `add()` --- stages an object in the session.
-   `flush()` --- sends pending SQL to the database within the current
    transaction.
-   `commit()` --- commits the transaction.
-   `refresh()` --- reloads database-generated/current values.
-   `rollback()` --- abandons the current transaction.

Explain these in the context of the actual function, not as disconnected
definitions.

## 6. Business and engineering decisions to understand

Pay particular attention to these design choices:

  -----------------------------------------------------------------------
  Decision                            What I should understand
  ----------------------------------- -----------------------------------
  FastAPI routers                     Why HTTP concerns are separated by
                                      resource

  Pydantic schemas                    Why API input/output contracts
                                      differ from ORM models

  Service layer                       Where business rules belong and why
                                      routes should stay thin

  Repository layer                    How database access is organized
                                      and when abstraction helps

  SQLAlchemy async sessions           Transaction boundaries and
                                      concurrent request safety

  SQLite                              Why it suits a local-first
                                      application and its concurrency
                                      limits

  Alembic                             How schema changes are versioned
                                      and deployed safely

  Version fields/history              How stale updates and record
                                      restoration are handled

  Idempotency                         How duplicate requests are
                                      recognized and prevented

  Access boundary                     Why file paths must be restricted
                                      and validated

  Background worker                   Why long-running work is persisted
                                      and processed separately

  LangGraph                           Why a graph is useful for LLM/tool
                                      orchestration

  Central LLM gateway                 Why provider calls, reliability,
                                      and accounting are centralized

  Usage records                       How cost and token consumption
                                      remain auditable
  -----------------------------------------------------------------------

For each decision, compare the chosen approach with one reasonable
alternative and explain the trade-off briefly.

## 7. Assignment awareness

Keep three things separate during explanations:

1.  **Assignment requirement:** what the milestone/brief explicitly
    asked for.
2.  **Implementation:** what this repository actually does.
3.  **Design decision:** how the implementation satisfies the
    requirement.

If the exact assignment wording is needed and is not available in the
current chat/files, ask me for the relevant PDF/page. Do not invent or
infer requirements.

Also distinguish completed functionality from incomplete, untested, or
future functionality. A README or route existing does not prove the
feature is fully tested.

## 8. Rules for limited time

-   Start with the big picture, then explain the most important files.
-   Prioritize request flows, database behavior, and design decisions
    over minor syntax.
-   Explain unfamiliar Python/SQLAlchemy/LangChain syntax only when it
    appears in the code we are studying.
-   Do not teach all of FastAPI, SQLAlchemy, or LangGraph separately.
-   Do not generate large replacement code unless I ask for
    implementation help.
-   If a file is long, divide it into logical sections and tell me what
    can safely be skimmed.
-   At the end of an explanation, give me a short recap I can revise
    quickly.

## 9. First session checklist

When beginning with the uploaded ZIP:

-   [ ] Inspect the repository tree and identify the actual
    source/test/docs files.
-   [ ] Identify the project entry point and application factory.
-   [ ] Read `pyproject.toml`.
-   [ ] Draw the actual application startup flow.
-   [ ] Explain how configuration is loaded and validated.
-   [ ] Explain how the database engine and session factory are created.
-   [ ] Explain how routers, middleware, dependencies, and the job
    worker are wired.
-   [ ] Start tracing one request from HTTP entry to database and
    response.

Do not attempt to explain every file in the first response. First show
me the architecture and the exact study sequence, then begin with the
first important file.

## 10. Security note for the supplied project ZIP

The ZIP supplied for study may contain local runtime artifacts such as
`.env`, a SQLite database, logs, or Git metadata. Treat these as private
local data, not source code.

-   Never print, quote, or reproduce secret values from `.env`.
-   Do not include API keys, bearer tokens, or credentials in notes or
    generated documentation.
-   Do not treat the local database or logs as safe to publish.
-   For a shareable source archive, exclude `.env`, local database
    files, logs, virtual environments, caches, and `.git` unless
    specifically required.
-   If a real credential was accidentally committed or shared,
    rotate/revoke it; deleting it from the latest file alone does not
    invalidate it.

## 11. My goal at the end

I should be able to:

-   Draw the architecture without looking at the repository.
-   Explain how the application starts.
-   Trace a request through router, schema, service, repository/model,
    and database.
-   Explain why each important file and layer exists.
-   Explain transaction handling, migrations, authentication,
    validation, and error handling.
-   Explain how background jobs work.
-   Trace an LLM request through the gateway, graph, tools, and usage
    tracking.
-   Defend the major design decisions and discuss their trade-offs.
-   Debug common failures without blindly changing code.

**Teaching style:** concise, practical, honest, and function-focused.
Assume I know basic Python but may not know the framework-specific
behavior. Help me understand the project I actually built.
