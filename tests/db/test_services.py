from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import pytest
from sqlalchemy import text

from assistant.services.event_service import EventService
from assistant.services.exceptions import (
    ConflictError,
    NotFoundError,
    ValidationError,
)
from assistant.services.note_service import NoteService
from assistant.services.task_service import TaskService


@pytest.mark.asyncio
async def test_task_service_create_get_update_and_stale_conflict(session):
    tasks = TaskService(session)

    task = await tasks.create(
        title="Write report",
        description="M3 service",
        tags=["work"],
    )
    assert task.version == 1

    fetched = await tasks.get(task.id)
    assert fetched.title == "Write report"

    updated = await tasks.update(
        task.id,
        expected_version=1,
        changes={"title": "Submit report", "status": "in_progress"},
    )
    assert updated.version == 2

    with pytest.raises(ConflictError):
        await tasks.update(
            task.id,
            expected_version=1,
            changes={"status": "completed"},
        )


@pytest.mark.asyncio
async def test_task_service_rejects_invalid_service_input(session):
    tasks = TaskService(session)

    with pytest.raises(ValidationError, match="title"):
        await tasks.create(title="   ")

    with pytest.raises(ValidationError, match="timezone"):
        await tasks.create(
            title="No timezone",
            due_at=datetime.now(),
        )


@pytest.mark.asyncio
async def test_note_service_crud_and_missing_record(session):
    notes = NoteService(session)

    note = await notes.create(title="Learning", body="M3", tags=["study"])
    updated = await notes.update(
        note.id,
        expected_version=1,
        changes={"body": "Updated"},
    )
    assert updated.body == "Updated"
    assert updated.version == 2

    await notes.delete(note.id)
    with pytest.raises(NotFoundError):
        await notes.get(note.id)


@pytest.mark.asyncio
async def test_event_service_create_timezone_validation(session):
    events = EventService(session)
    zone = ZoneInfo("America/New_York")
    start = datetime(2026, 3, 7, 9, tzinfo=zone)
    end = datetime(2026, 3, 7, 10, tzinfo=zone)

    event = await events.create(
        title="Stand-up",
        start_at=start,
        end_at=end,
        timezone_name="America/New_York",
        recurrence={"frequency": "daily", "interval": 1},
    )

    assert event.timezone == "America/New_York"
    assert event.recurrence["frequency"] == "daily"

    with pytest.raises(ValidationError, match="timezone"):
        await events.create(
            title="Bad time",
            start_at=datetime(2026, 3, 7, 9),
            end_at=datetime(2026, 3, 7, 10),
            timezone_name="UTC",
        )


@pytest.mark.asyncio
async def test_event_service_recurrence_handles_dst_and_exception(session):
    events = EventService(session)
    zone = ZoneInfo("America/New_York")
    start = datetime(2026, 3, 7, 9, tzinfo=zone)
    end = datetime(2026, 3, 7, 10, tzinfo=zone)
    exception = datetime(2026, 3, 8, 9, tzinfo=zone)

    event = await events.create(
        title="Daily review",
        start_at=start,
        end_at=end,
        timezone_name="America/New_York",
        recurrence={
            "frequency": "daily",
            "interval": 1,
            "exceptions": [exception],
        },
    )

    range_start = datetime(2026, 3, 7, 0, tzinfo=zone)
    range_end = datetime(2026, 3, 10, 23, tzinfo=zone)
    occurrences = events.list_occurrences(event, range_start, range_end)

    assert len(occurrences) == 3
    assert occurrences[0]["start_at"].utcoffset() == timedelta(hours=-5)
    assert occurrences[1]["start_at"].utcoffset() == timedelta(hours=-4)


@pytest.mark.asyncio
async def test_task_service_snapshot_is_created(session):
    tasks = TaskService(session)
    task = await tasks.create(title="Snapshot me")
    await tasks.update(
        task.id,
        expected_version=1,
        changes={"description": "A changed description"},
    )

    history = await session.execute(
        text(
            "SELECT COUNT(*) FROM record_history "
            "WHERE record_type = 'task' AND record_id = :task_id"
        ),
        {"task_id": task.id},
    )
    assert history.scalar_one() >= 2
