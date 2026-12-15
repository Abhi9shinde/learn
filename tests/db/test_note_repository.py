from datetime import datetime, timezone

import pytest
from sqlalchemy.ext.asyncio import create_async_engine, async_sessionmaker
import pytest_asyncio

from assistant.db.base import Base
from assistant.models.note import Note
from assistant.db.repositories.note_repository import NoteRepository
from assistant.db.history import save_snapshot, get_snapshot


@pytest.mark.asyncio
async def test_note_crud(session):
    repo = NoteRepository(session)

    now = datetime.now(timezone.utc)
    note = Note(
        id="n1",
        title="Test note",
        body="Hello",
        tags=[],
        created_at=now,
        updated_at=now,
    )

    await repo.create(note)
    await session.commit()

    fetched = await repo.get_by_id("n1")
    assert fetched is not None
    assert fetched.title == "Test note"

    fetched.title = "Updated"
    await repo.update(fetched)
    await session.commit()

    assert (await repo.get_by_id("n1")).title == "Updated"

    await repo.delete(fetched)
    await session.commit()

    assert await repo.get_by_id("n1") is None


@pytest.mark.asyncio
async def test_note_history_snapshots(session):
    first = await save_snapshot(
        session,
        "note",
        "1",
        {"title": "Learn Python", "body": "Basics"},
    )

    second = await save_snapshot(
        session,
        "note",
        "1",
        {"title": "Learn Python", "body": "Basics and SQL"},
    )

    assert first.version == 1
    assert second.version == 2

    old_snapshot = await get_snapshot(session, "note", "1", 1)

    assert old_snapshot == {
        "title": "Learn Python",
        "body": "Basics",
    }


@pytest.mark.asyncio
async def test_restore_note_snapshot(session):
    from assistant.db.history import save_snapshot, restore_note

    now = datetime.now(timezone.utc)

    note = Note(
        id="test-note-1",
        title="Updated title",
        body="Updated body",
        tags=[],
        created_at=now,
        updated_at=now,
    )
    session.add(note)
    await session.flush()

    await save_snapshot(
        session,
        "note",
        str(note.id),
        {
            "title": "Original title",
            "body": "Original body",
            "tags": [],
        },
    )

    restored = await restore_note(session, str(note.id), 1)

    assert restored.title == "Original title"
    assert restored.body == "Original body"
