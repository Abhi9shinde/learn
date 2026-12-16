from __future__ import annotations

import asyncio
import inspect
import logging
from collections.abc import Awaitable, Callable
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from assistant.config import Settings
from assistant.models.job import Job
from assistant.services.access import AccessBoundary
from assistant.services.job_service import (
    JobCancelled,
    JobService,
    RetryableJobError,
)

JobHandler = Callable[[dict[str, Any], "JobContext"], Awaitable[None]]


class JobContext:
    def __init__(
        self,
        session_factory: async_sessionmaker[AsyncSession],
        job: Job,
        settings: Settings,
    ):
        self.session_factory = session_factory
        self.job_id = job.id
        self.checkpoint = job.checkpoint
        self.access = AccessBoundary(settings.permitted_folders)

    def resolve_file_path(self, path: str | Path) -> Path:
        return self.access.resolve(path)

    async def report_progress(
        self,
        progress: int,
        message: str | None = None,
        *,
        checkpoint: dict | None = None,
    ) -> None:
        if checkpoint is not None:
            self.checkpoint = checkpoint
        async with self.session_factory() as session:
            await JobService(session).update_progress(
                self.job_id,
                progress=progress,
                message=message,
                checkpoint=self.checkpoint,
            )

    async def raise_if_cancelled(self) -> None:
        async with self.session_factory() as session:
            cancelled = await JobService(session).cancellation_requested(
                self.job_id
            )
        if cancelled:
            raise JobCancelled("Job cancellation was requested.")

    async def run_blocking(
        self,
        function: Callable[..., Any],
        *args: Any,
        **kwargs: Any,
    ) -> Any:
        return await asyncio.to_thread(function, *args, **kwargs)


class JobWorker:
    def __init__(
        self,
        session_factory: async_sessionmaker[AsyncSession],
        *,
        handlers: dict[str, JobHandler] | None = None,
        settings: Settings,
        max_concurrent: int,
        poll_interval: float = 0.25,
        retry_base_delay: float = 1.0,
    ):
        if max_concurrent < 1:
            raise ValueError("max_concurrent must be at least 1.")
        if poll_interval <= 0 or retry_base_delay < 0:
            raise ValueError("Worker timing values are invalid.")

        self.session_factory = session_factory
        self.handlers = handlers or {}
        self.settings = settings
        self.max_concurrent = max_concurrent
        self.poll_interval = poll_interval
        self.retry_base_delay = retry_base_delay
        self.logger = logging.getLogger("assistant")
        self._stop_requested = asyncio.Event()
        self._runner: asyncio.Task | None = None
        self._active: dict[str, asyncio.Task] = {}

    async def start(self) -> None:
        if self._runner is not None:
            return
        async with self.session_factory() as session:
            recovered = await JobService(session).recover_interrupted()
        if recovered:
            self.logger.info(
                f"jobs.recovered count={recovered}",
                extra={"run_id": "job-worker"},
            )
        self._stop_requested.clear()
        self._runner = asyncio.create_task(self._run())

    async def stop(self) -> None:
        if self._runner is None:
            return
        self._stop_requested.set()
        await self._runner
        self._runner = None

    async def _claim_next(self) -> Job | None:
        async with self.session_factory() as session:
            return await JobService(session).claim_next()

    async def _run(self) -> None:
        while not self._stop_requested.is_set():
            for job_id, task in list(self._active.items()):
                if task.done():
                    self._active.pop(job_id, None)
                    if not task.cancelled():
                        try:
                            task.result()
                        except Exception:
                            self.logger.exception(
                                f"job.worker_task_error job_id={job_id}",
                                extra={"run_id": job_id},
                            )

            while len(self._active) < self.max_concurrent:
                job = await self._claim_next()
                if job is None:
                    break
                task = asyncio.create_task(self._execute(job))
                self._active[job.id] = task

            try:
                await asyncio.wait_for(
                    self._stop_requested.wait(),
                    timeout=self.poll_interval,
                )
            except TimeoutError:
                pass

        if self._active:
            await asyncio.gather(*self._active.values(), return_exceptions=True)

    async def _execute(self, job: Job) -> None:
        created_at = job.created_at
        if created_at.tzinfo is None:
            created_at = created_at.replace(tzinfo=timezone.utc)
        queue_wait = max(
            0.0,
            (datetime.now(timezone.utc) - created_at).total_seconds(),
        )
        self.logger.info(
            f"job.started job_id={job.id} type={job.job_type} "
            f"attempt={job.attempts} queue_wait_seconds={queue_wait:.6f}",
            extra={"run_id": job.id},
        )
        handler = self.handlers.get(job.job_type)
        try:
            if handler is None:
                raise ValueError(f"No handler registered for job type '{job.job_type}'.")
            if not inspect.iscoroutinefunction(handler):
                raise TypeError("Job handlers must be async functions.")

            context = JobContext(self.session_factory, job, self.settings)
            await context.raise_if_cancelled()
            await handler(job.payload, context)
            async with self.session_factory() as session:
                completed = await JobService(session).complete(job.id)
            if completed.status == "cancelled":
                self._log_transition("job.cancelled", job)
            else:
                self._log_transition("job.completed", job)
        except JobCancelled:
            async with self.session_factory() as session:
                await JobService(session).complete(job.id)
            self._log_transition("job.cancelled", job)
        except Exception as exc:
            retryable = isinstance(exc, RetryableJobError)
            retry_delay = self.retry_base_delay * (2 ** max(job.attempts - 1, 0))
            async with self.session_factory() as session:
                failed = await JobService(session).fail(
                    job.id,
                    error=f"{type(exc).__name__}: {exc}",
                    retryable=retryable,
                    retry_delay_seconds=retry_delay,
                )
            if failed.status == "queued":
                self.logger.warning(
                    f"job.retry_scheduled job_id={job.id} "
                    f"attempt={job.attempts} delay_seconds={retry_delay}",
                    extra={"run_id": job.id},
                )
            elif failed.status == "cancelled":
                self._log_transition("job.cancelled", job)
            else:
                self.logger.error(
                    f"job.failed job_id={job.id} "
                    f"attempt={job.attempts} error_type={type(exc).__name__}",
                    extra={"run_id": job.id},
                )

    def _log_transition(self, event: str, job: Job) -> None:
        self.logger.info(
            f"{event} job_id={job.id} type={job.job_type} "
            f"attempt={job.attempts}",
            extra={"run_id": job.id},
        )
