from datetime import datetime, timezone

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker
from sqlalchemy import text

from assistant.models.note import Note
from assistant.models.conversation import Conversation
from assistant.models.message import Message


@pytest.mark.asyncio
async def test_rollback_removes_uncommitted_note(session):
    now = datetime.now(timezone.utc)

    note = Note(
        id="rollback-note",
        title="Temporary",
        body="Should not persist",
        tags=[],
        created_at=now,
        updated_at=now,
    )

    session.add(note)
    await session.flush()

    await session.rollback()

    result = await session.scalar(select(Note).where(Note.id == "rollback-note"))

    assert result is None


@pytest.mark.asyncio
async def test_committed_note_persists_across_sessions(session):
    now = datetime.now(timezone.utc)

    note = Note(
        id="persist-note",
        title="Persistent",
        body="Committed data",
        tags=[],
        created_at=now,
        updated_at=now,
    )

    session.add(note)
    await session.commit()

    # Open a separate session using the same engine
    factory = async_sessionmaker(
        bind=session.bind,
        expire_on_commit=False,
    )

    async with factory() as second_session:
        result = await second_session.scalar(
            select(Note).where(Note.id == "persist-note")
        )

    assert result is not None
    assert result.title == "Persistent"


@pytest.mark.asyncio
async def test_note_persists_in_file_database(tmp_path):
    from sqlalchemy.ext.asyncio import create_async_engine, async_sessionmaker
    from assistant.db.base import Base

    db_path = tmp_path / "test.db"
    url = f"sqlite+aiosqlite:///{db_path}"

    engine = create_async_engine(url)

    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    factory = async_sessionmaker(engine, expire_on_commit=False)

    now = datetime.now(timezone.utc)

    async with factory() as session:
        session.add(
            Note(
                id="disk-note",
                title="Disk persistence",
                body="Saved to file",
                tags=[],
                created_at=now,
                updated_at=now,
            )
        )
        await session.commit()

    async with factory() as session:
        result = await session.get(Note, "disk-note")
        assert result is not None
        assert result.title == "Disk persistence"

    await engine.dispose()


# @pytest.mark.asyncio
# async def test_deleting_conversation_cascades_messages(session):
#     now = datetime.now(timezone.utc)

#     conversation = Conversation(
#         id="conv-1",
#         started_at=now,
#         incognito=False,
#         learning_paused=False,
#     )
#     session.add(conversation)
#     await session.flush()

#     message = Message(
#         conversation_id="conv-1",
#         role="user",
#         content="Hello",
#         ts=now,
#     )
#     session.add(message)
#     await session.commit()

#     await session.delete(conversation)
#     await session.flush()
#     await session.commit()

#     print("FK:", await session.scalar(text("PRAGMA foreign_keys")))
#     print(
#         "Remaining:",
#         await session.scalar(
#             text("SELECT COUNT(*) FROM messages WHERE conversation_id='conv-1'")
#         ),
#     )

#     assert await session.get(Conversation, "conv-1") is None
#     assert await session.get(Message, message.id) is None
