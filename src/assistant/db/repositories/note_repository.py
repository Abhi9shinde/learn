from sqlalchemy.ext.asyncio import AsyncSession

from assistant.db.repositories.base_repository import BaseRepository
from assistant.models.note import Note


class NoteRepository(BaseRepository[Note]):
    def __init__(self, session: AsyncSession):
        super().__init__(session, Note)
