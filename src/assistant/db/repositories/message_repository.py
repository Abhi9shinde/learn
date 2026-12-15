from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from assistant.db.repositories.base_repository import BaseRepository
from assistant.models.message import Message


class MessageRepository(BaseRepository[Message]):
    def __init__(self, session: AsyncSession):
        super().__init__(session, Message)

    async def get_by_conversation(self, conversation_id: str) -> list[Message]:
        result = await self.session.scalars(
            select(Message)
            .where(Message.conversation_id == conversation_id)
            .order_by(Message.id)
        )
        return list(result.all())
