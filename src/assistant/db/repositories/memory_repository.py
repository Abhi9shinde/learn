from sqlalchemy.ext.asyncio import AsyncSession

from assistant.db.repositories.base_repository import BaseRepository
from assistant.models.memory import Memory


class MemoryRepository(BaseRepository[Memory]):
    def __init__(self, session: AsyncSession):
        super().__init__(session, Memory)
