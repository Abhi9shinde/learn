from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from assistant.db.repositories.base_repository import BaseRepository
from assistant.models.record_history import RecordHistory


class HistoryRepository(BaseRepository[RecordHistory]):
    def __init__(self, session: AsyncSession):
        super().__init__(session, RecordHistory)

    async def get_versions(
        self,
        record_type: str,
        record_id: str,
    ) -> list[RecordHistory]:
        result = await self.session.scalars(
            select(RecordHistory)
            .where(
                RecordHistory.record_type == record_type,
                RecordHistory.record_id == record_id,
            )
            .order_by(RecordHistory.version)
        )
        return list(result.all())
