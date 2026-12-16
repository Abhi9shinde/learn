from datetime import datetime, timedelta, timezone
from uuid import uuid4

from sqlalchemy import case, false, update
from sqlalchemy.ext.asyncio import AsyncSession

from assistant.db.repositories.job_repository import JobRepository
from assistant.logging_setup import redact_sensitive_data
from assistant.models.job import Job
from assistant.services.exceptions import (
    ConflictError,
    NotFoundError,
    ValidationError,
)


class RetryableJobError(Exception):
    """A job handler may raise this to request a delayed retry."""


class JobCancelled(Exception):
    """Raised inside a handler when cancellation has been requested."""


class JobService:
    def __init__(self, session: AsyncSession):
        self.session = session
        self.repository = JobRepository(session)

    async def create(
        self,
        *,
        job_type: str,
        payload: dict,
        max_attempts: int = 3,
    ) -> Job:
        job_type = job_type.strip()
        if not job_type or len(job_type) > 100:
            raise ValidationError("job_type must contain 1 to 100 characters.")
        if not isinstance(payload, dict):
            raise ValidationError("Job payload must be an object.")
        if max_attempts < 1:
            raise ValidationError("max_attempts must be at least 1.")

        now = datetime.now(timezone.utc)
        job = Job(
            id=str(uuid4()),
            job_type=job_type,
            payload=payload,
            status="queued",
            attempts=0,
            max_attempts=max_attempts,
            next_attempt_at=now,
            created_at=now,
            updated_at=now,
            progress=0,
            progress_message="Queued",
            cancel_requested=False,
        )
        await self.repository.create(job)
        await self.session.commit()
        return job

    async def get(self, job_id: str) -> Job:
        job = await self.repository.get_by_id(job_id)
        if job is None:
            raise NotFoundError("Job not found.")
        return job

    async def list_recent(self, limit: int = 100) -> list[Job]:
        return await self.repository.list_recent(limit)

    async def cancel(self, job_id: str) -> Job:
        job = await self.get(job_id)
        now = datetime.now(timezone.utc)
        if job.status == "queued":
            result = await self.session.execute(
                update(Job)
                .where(Job.id == job_id, Job.status == "queued")
                .values(
                    status="cancelled",
                    cancel_requested=True,
                    finished_at=now,
                    updated_at=now,
                    progress_message="Cancelled before execution",
                )
                .execution_options(synchronize_session=False)
            )
            if not result.rowcount:
                await self.session.refresh(job)
        if job.status == "running" and not job.cancel_requested:
            await self.session.execute(
                update(Job)
                .where(
                    Job.id == job_id,
                    Job.status == "running",
                    Job.cancel_requested.is_(False),
                )
                .values(
                    cancel_requested=True,
                    updated_at=now,
                    progress_message="Cancellation requested",
                )
                .execution_options(synchronize_session=False)
            )
        await self.session.commit()
        await self.session.refresh(job)
        return job

    async def claim_next(self) -> Job | None:
        return await self.repository.claim_next(datetime.now(timezone.utc))

    async def recover_interrupted(self) -> int:
        now = datetime.now(timezone.utc)
        cancelled = await self.session.execute(
            update(Job)
            .where(
                Job.status == "running",
                Job.cancel_requested.is_(True),
            )
            .values(
                status="cancelled",
                finished_at=now,
                updated_at=now,
                progress_message="Cancelled during shutdown",
            )
        )
        exhausted = await self.session.execute(
            update(Job)
            .where(
                Job.status == "running",
                Job.cancel_requested.is_(False),
                Job.attempts >= Job.max_attempts,
            )
            .values(
                status="failed",
                finished_at=now,
                updated_at=now,
                error="Worker stopped during the final attempt.",
                progress_message="Failed after interruption",
            )
        )
        requeued = await self.session.execute(
            update(Job)
            .where(
                Job.status == "running",
                Job.cancel_requested.is_(False),
                Job.attempts < Job.max_attempts,
            )
            .values(
                status="queued",
                next_attempt_at=now,
                updated_at=now,
                started_at=None,
                progress_message="Resuming after interruption",
            )
        )
        await self.session.commit()
        return (
            (cancelled.rowcount or 0)
            + (exhausted.rowcount or 0)
            + (requeued.rowcount or 0)
        )

    async def update_progress(
        self,
        job_id: str,
        *,
        progress: int,
        message: str | None,
        checkpoint: dict | None,
    ) -> Job:
        if not 0 <= progress <= 100:
            raise ValidationError("Progress must be between 0 and 100.")
        result = await self.session.execute(
            update(Job)
            .where(
                Job.id == job_id,
                Job.status == "running",
                Job.cancel_requested.is_(False),
            )
            .values(
                progress=progress,
                progress_message=message,
                checkpoint=checkpoint,
                updated_at=datetime.now(timezone.utc),
            )
            .execution_options(synchronize_session=False)
        )
        if not result.rowcount:
            job = await self.get(job_id)
            if job.cancel_requested or job.status == "cancelled":
                raise JobCancelled("Job cancellation was requested.")
            raise ConflictError("Progress can only be updated for a running job.")
        await self.session.commit()
        return await self.get(job_id)

    async def cancellation_requested(self, job_id: str) -> bool:
        job = await self.get(job_id)
        return job.status == "cancelled" or job.cancel_requested

    async def complete(self, job_id: str) -> Job:
        now = datetime.now(timezone.utc)
        cancelled = Job.cancel_requested.is_(True)
        result = await self.session.execute(
            update(Job)
            .where(Job.id == job_id, Job.status == "running")
            .values(
                status=case((cancelled, "cancelled"), else_="completed"),
                progress=case((cancelled, Job.progress), else_=100),
                progress_message=case(
                    (cancelled, "Cancelled"),
                    else_="Completed",
                ),
                error=case((cancelled, Job.error), else_=None),
                finished_at=now,
                updated_at=now,
            )
            .returning(Job)
            .execution_options(synchronize_session=False)
        )
        job = result.scalar_one_or_none()
        if job is None:
            raise ConflictError("Only a running job can be completed.")
        await self.session.commit()
        return job

    async def fail(
        self,
        job_id: str,
        *,
        error: str,
        retryable: bool,
        retry_delay_seconds: float,
    ) -> Job:
        now = datetime.now(timezone.utc)
        can_retry = (
            (Job.attempts < Job.max_attempts) & Job.cancel_requested.is_(False)
            if retryable
            else false()
        )
        cancelled = Job.cancel_requested.is_(True)
        result = await self.session.execute(
            update(Job)
            .where(Job.id == job_id, Job.status == "running")
            .values(
                status=case(
                    (cancelled, "cancelled"),
                    (can_retry, "queued"),
                    else_="failed",
                ),
                next_attempt_at=case(
                    (can_retry, now + timedelta(seconds=retry_delay_seconds)),
                    else_=Job.next_attempt_at,
                ),
                finished_at=case((can_retry, None), else_=now),
                updated_at=now,
                error=redact_sensitive_data(error)[:2000],
                progress_message=case(
                    (cancelled, "Cancelled"),
                    (can_retry, "Retry scheduled"),
                    else_="Failed",
                ),
            )
            .returning(Job)
            .execution_options(synchronize_session=False)
        )
        job = result.scalar_one_or_none()
        if job is None:
            raise ConflictError("Only a running job can fail.")
        await self.session.commit()
        return job
