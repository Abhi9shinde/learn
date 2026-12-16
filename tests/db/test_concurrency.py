from datetime import datetime, timezone

import pytest
from sqlalchemy.ext.asyncio import async_sessionmaker
from sqlalchemy.orm.exc import StaleDataError

from assistant.models.note import Note


@pytest.mark.asyncio
async def test_note_update_increments_version(session):
    now = datetime.now(timezone.utc)
    note = Note(
        id="version-note",
        title="Initial Title",
        body="Initial Body",
        tags=[],
        created_at=now,
        updated_at=now,
    )
    session.add(note)
    await session.commit()

    assert note.version == 1

    note.title = "Updated Title"
    await session.commit()

    assert note.version == 2


@pytest.mark.asyncio
async def test_concurrent_stale_update_raises_stale_data_error(session):
    now = datetime.now(timezone.utc)
    note = Note(
        id="concurrent-note",
        title="Original Title",
        body="Original Body",
        tags=[],
        created_at=now,
        updated_at=now,
    )
    session.add(note)
    await session.commit()

    # Create two independent sessions connected to the same isolated test database
    factory = async_sessionmaker(bind=session.bind, expire_on_commit=False)

    async with factory() as session_a, factory() as session_b:
        note_a = await session_a.get(Note, "concurrent-note")
        note_b = await session_b.get(Note, "concurrent-note")

        assert note_a is not None
        assert note_b is not None
        assert note_a.version == 1
        assert note_b.version == 1

        # First writer commits successfully -> increments version to 2
        note_a.title = "Writer A Title"
        await session_a.commit()
        assert note_a.version == 2

        # Second writer attempts to commit using stale version 1 -> must fail
        note_b.title = "Writer B Title"
        with pytest.raises(StaleDataError):
            await session_b.commit()

        await session_b.rollback()

        # Verify Writer A's committed state was preserved and not overwritten
        async with factory() as verify_session:
            final_note = await verify_session.get(Note, "concurrent-note")
            assert final_note is not None
            assert final_note.title == "Writer A Title"
            assert final_note.version == 2
