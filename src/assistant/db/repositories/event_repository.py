from sqlalchemy.ext.asyncio import AsyncSession

from assistant.db.repositories.base_repository import BaseRepository
from assistant.models.event import Event


class EventRepository(BaseRepository[Event]):
    def __init__(self, session: AsyncSession):
        super().__init__(session, Event)
