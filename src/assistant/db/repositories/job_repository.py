from datetime import datetime

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from assistant.db.repositories.base_repository import BaseRepository
from assistant.models.job import Job


class JobRepository(BaseRepository[Job]):
    def __init__(self, session: AsyncSession):
        super().__init__(session, Job)

    async def claim_next(self, now: datetime) -> Job | None:
        candidate_id = (
            select(Job.id)
            .where(
                Job.status == "queued",
                Job.next_attempt_at <= now,
            )
            .order_by(Job.created_at, Job.id)
            .limit(1)
            .scalar_subquery()
        )
        result = await self.session.execute(
            update(Job)
            .where(
                Job.id == candidate_id,
                Job.status == "queued",
                Job.next_attempt_at <= now,
            )
            .values(
                status="running",
                attempts=Job.attempts + 1,
                started_at=now,
                updated_at=now,
                progress_message="Running",
            )
            .returning(Job)
            .execution_options(synchronize_session=False)
        )
        job = result.scalar_one_or_none()
        await self.session.commit()
        return job

    async def list_recent(self, limit: int = 100) -> list[Job]:
        result = await self.session.scalars(
            select(Job).order_by(Job.created_at.desc(), Job.id).limit(limit)
        )
        return list(result.all())
