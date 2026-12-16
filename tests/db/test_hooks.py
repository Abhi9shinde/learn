import json

import pytest

from assistant.config import Settings
from assistant.services.hooks import HookManager
from assistant.services.task_service import TaskService


@pytest.mark.asyncio
async def test_task_hooks_record_changes_and_do_not_break_operations(
    session,
    tmp_path,
):
    settings = Settings.from_sources(
        environ={},
        overrides={"data_dir": tmp_path},
    )
    hooks = HookManager(settings)

    def failing_subscriber(event):
        raise RuntimeError("subscriber error")

    hooks.subscribe(failing_subscriber)
    tasks = TaskService(session, hooks=hooks)

    task = await tasks.create(title="Private task title")
    await tasks.update(
        task.id,
        expected_version=1,
        changes={"description": "Private description"},
    )
    await tasks.delete(task.id)

    lines = (
        tmp_path / "hooks" / "events.jsonl"
    ).read_text(encoding="utf-8").splitlines()
    events = [json.loads(line) for line in lines]

    assert [event["action"] for event in events] == [
        "created",
        "updated",
        "deleted",
    ]
    assert all(event["record_type"] == "task" for event in events)
    assert all(event["record_id"] == task.id for event in events)
    assert all("title" not in event for event in events)
    assert all("description" not in event for event in events)
