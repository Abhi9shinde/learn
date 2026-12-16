import asyncio
from datetime import datetime, timezone

from assistant.db.engine import create_database_engine
from assistant.db.session import create_session_factory
from assistant.db.repositories.note_repository import NoteRepository
from assistant.models.note import Note


async def main():
    engine = create_database_engine("assistant.db")
    async_session = create_session_factory(engine)

    try:
        async with async_session() as session:
            repo = NoteRepository(session)

            note = await repo.create(
                Note(
                    id="note-1",
                    title="Meeting",
                    body="Discuss project milestones",
                    created_at=datetime.now(timezone.utc),
                    updated_at=datetime.now(timezone.utc),
                )
            )

            await session.commit()

            print("Note created:", note)

    finally:
        await engine.dispose()


asyncio.run(main())
