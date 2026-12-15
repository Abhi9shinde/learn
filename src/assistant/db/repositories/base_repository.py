from typing import Generic, TypeVar

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

ModelType = TypeVar("ModelType")


class BaseRepository(Generic[ModelType]):
    def __init__(self, session: AsyncSession, model: type[ModelType]):
        self.session = session
        self.model = model

    async def get_by_id(self, record_id: str) -> ModelType | None:
        return await self.session.get(self.model, record_id)

    async def list_all(self) -> list[ModelType]:
        result = await self.session.scalars(select(self.model))
        return list(result.all())

    async def create(self, record: ModelType) -> ModelType:
        self.session.add(record)
        await self.session.flush()
        return record

    async def update(self, record: ModelType) -> ModelType:
        await self.session.flush()
        return record

    async def delete(self, record: ModelType) -> None:
        await self.session.delete(record)
        await self.session.flush()
