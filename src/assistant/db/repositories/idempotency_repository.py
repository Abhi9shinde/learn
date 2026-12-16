from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from assistant.models.idempotency import IdempotencyRecord


class IdempotencyRepository:
    def __init__(self, session: AsyncSession):
        self.session = session

    async def get(
        self,
        key: str,
        method: str,
        path: str,
    ) -> IdempotencyRecord | None:
        return await self.session.scalar(
            select(IdempotencyRecord).where(
                IdempotencyRecord.key == key,
                IdempotencyRecord.method == method,
                IdempotencyRecord.path == path,
            )
        )

    async def create(self, record: IdempotencyRecord) -> IdempotencyRecord:
        self.session.add(record)
        await self.session.flush()
        return record
