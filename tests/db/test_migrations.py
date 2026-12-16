import os
import sqlite3
import subprocess
import sys
from pathlib import Path


def test_upgrade_adds_versions_to_existing_tasks_and_workflows(tmp_path):
    project_root = Path(__file__).resolve().parents[2]
    environment = os.environ.copy()
    environment["ASSISTANT_DATA_DIR"] = str(tmp_path)

    subprocess.run(
        [sys.executable, "-m", "alembic", "upgrade", "541af8a66ef6"],
        cwd=project_root,
        env=environment,
        check=True,
        capture_output=True,
        text=True,
    )

    database = tmp_path / "assistant.db"
    with sqlite3.connect(database) as connection:
        connection.execute(
            """
            INSERT INTO tasks (
                id, title, description, status, priority, due_at, tags,
                project, recurrence, created_at, updated_at
            ) VALUES (
                'existing-task', 'Existing task', '', 'open', 'medium', NULL,
                '[]', NULL, NULL, '2026-01-01T00:00:00+00:00',
                '2026-01-01T00:00:00+00:00'
            )
            """
        )
        connection.execute(
            """
            INSERT INTO workflows (
                id, name, definition, status, created_at, updated_at
            ) VALUES (
                'existing-workflow', 'Existing workflow', '{}', 'active',
                '2026-01-01T00:00:00+00:00',
                '2026-01-01T00:00:00+00:00'
            )
            """
        )

    subprocess.run(
        [sys.executable, "-m", "alembic", "upgrade", "head"],
        cwd=project_root,
        env=environment,
        check=True,
        capture_output=True,
        text=True,
    )

    with sqlite3.connect(database) as connection:
        task_version = connection.execute(
            "SELECT version FROM tasks WHERE id = 'existing-task'"
        ).fetchone()[0]
        workflow_version = connection.execute(
            "SELECT version FROM workflows WHERE id = 'existing-workflow'"
        ).fetchone()[0]
        revision = connection.execute(
            "SELECT version_num FROM alembic_version"
        ).fetchone()[0]

    assert task_version == 1
    assert workflow_version == 1
    assert revision == "b7e19d6a4c02"
