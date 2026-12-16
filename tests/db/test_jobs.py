import asyncio
import time

import pytest
import pytest_asyncio
from sqlalchemy import update
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from assistant.config import Settings
from assistant.db.base import Base
from assistant.models.job import Job
from assistant.services.exceptions import PermissionError
from assistant.services.job_service import JobService, RetryableJobError
from assistant.services.job_worker import JobContext, JobWorker


@pytest_asyncio.fixture
async def job_store(tmp_path):
    engine = create_async_engine(
        f"sqlite+aiosqlite:///{tmp_path / 'jobs.db'}",
        connect_args={"timeout": 5.0},
    )
    async with engine.begin() as connection:
        await connection.run_sync(Base.metadata.create_all)
    factory = async_sessionmaker(engine, expire_on_commit=False)
    yield factory
    await engine.dispose()


def worker_settings(tmp_path, concurrency=2):
    return Settings.from_sources(
        environ={},
        overrides={
            "data_dir": tmp_path,
            "job_worker_concurrency": concurrency,
        },
    )


async def wait_for_status(factory, job_id, status, timeout=3):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        async with factory() as session:
            job = await JobService(session).get(job_id)
        if job.status == status:
            return job
        await asyncio.sleep(0.01)
    raise AssertionError(f"Job {job_id} did not reach status {status!r}.")


@pytest.mark.asyncio
async def test_create_and_retrieve_job(job_store):
    async with job_store() as session:
        service = JobService(session)
        created = await service.create(
            job_type="index_document",
            payload={"path": "notes.txt"},
        )
        fetched = await service.get(created.id)

    assert fetched.id == created.id
    assert fetched.status == "queued"
    assert fetched.attempts == 0
    assert fetched.payload == {"path": "notes.txt"}


@pytest.mark.asyncio
async def test_job_context_resolves_paths_with_m3_access_boundary(
    job_store,
    tmp_path,
):
    allowed = tmp_path / "allowed"
    allowed.mkdir()
    outside = tmp_path / "outside.txt"

    async with job_store() as session:
        job = await JobService(session).create(job_type="import", payload={})

    settings = Settings.from_sources(
        environ={},
        overrides={
            "data_dir": tmp_path,
            "permitted_folders": [allowed],
        },
    )
    context = JobContext(job_store, job, settings)

    assert context.resolve_file_path(allowed / "document.txt") == (
        allowed / "document.txt"
    ).resolve()
    with pytest.raises(PermissionError):
        context.resolve_file_path(str(outside))


@pytest.mark.asyncio
async def test_worker_completes_job_and_persists_progress(job_store, tmp_path):
    progress_saved = asyncio.Event()
    finish_handler = asyncio.Event()

    async def handler(payload, context: JobContext):
        await context.report_progress(
            40,
            "Reading documents",
            checkpoint={"last_document": "one"},
        )
        progress_saved.set()
        await finish_handler.wait()

    worker = JobWorker(
        job_store,
        handlers={"index": handler},
        settings=worker_settings(tmp_path, concurrency=1),
        max_concurrent=1,
        poll_interval=0.01,
    )
    await worker.start()
    async with job_store() as session:
        job = await JobService(session).create(job_type="index", payload={})

    await asyncio.wait_for(progress_saved.wait(), timeout=2)
    async with job_store() as session:
        running = await JobService(session).get(job.id)
    assert running.status == "running"
    assert running.progress == 40
    assert running.checkpoint == {"last_document": "one"}

    finish_handler.set()
    completed = await wait_for_status(job_store, job.id, "completed")
    await worker.stop()

    assert completed.progress == 100
    assert completed.attempts == 1


@pytest.mark.asyncio
async def test_retryable_failure_uses_increasing_delay_then_completes(
    job_store,
    tmp_path,
):
    calls = 0

    async def handler(payload, context):
        nonlocal calls
        calls += 1
        if calls < 3:
            raise RetryableJobError("temporary failure")

    worker = JobWorker(
        job_store,
        handlers={"retry": handler},
        settings=worker_settings(tmp_path, concurrency=1),
        max_concurrent=1,
        poll_interval=0.005,
        retry_base_delay=0.01,
    )
    await worker.start()
    async with job_store() as session:
        job = await JobService(session).create(
            job_type="retry",
            payload={},
            max_attempts=3,
        )

    completed = await wait_for_status(job_store, job.id, "completed")
    await worker.stop()

    assert calls == 3
    assert completed.attempts == 3


@pytest.mark.asyncio
async def test_retry_exhaustion_marks_job_permanently_failed(job_store, tmp_path):
    async def handler(payload, context):
        raise RetryableJobError("still unavailable")

    worker = JobWorker(
        job_store,
        handlers={"always_fails": handler},
        settings=worker_settings(tmp_path, concurrency=1),
        max_concurrent=1,
        poll_interval=0.005,
        retry_base_delay=0.005,
    )
    await worker.start()
    async with job_store() as session:
        job = await JobService(session).create(
            job_type="always_fails",
            payload={},
            max_attempts=2,
        )

    failed = await wait_for_status(job_store, job.id, "failed")
    await worker.stop()

    assert failed.attempts == 2
    assert "still unavailable" in failed.error


@pytest.mark.asyncio
async def test_queued_job_can_be_cancelled(job_store):
    async with job_store() as session:
        service = JobService(session)
        job = await service.create(job_type="not_started", payload={})
        cancelled = await service.cancel(job.id)

    assert cancelled.status == "cancelled"
    assert cancelled.cancel_requested is True
    assert cancelled.finished_at is not None


@pytest.mark.asyncio
async def test_running_job_cancels_cooperatively(job_store, tmp_path):
    started = asyncio.Event()

    async def handler(payload, context):
        started.set()
        while True:
            await context.raise_if_cancelled()
            await asyncio.sleep(0.01)

    worker = JobWorker(
        job_store,
        handlers={"long": handler},
        settings=worker_settings(tmp_path, concurrency=1),
        max_concurrent=1,
        poll_interval=0.005,
    )
    await worker.start()
    async with job_store() as session:
        job = await JobService(session).create(job_type="long", payload={})

    await asyncio.wait_for(started.wait(), timeout=2)
    async with job_store() as session:
        requested = await JobService(session).cancel(job.id)
    assert requested.status == "running"
    assert requested.cancel_requested is True

    cancelled = await wait_for_status(job_store, job.id, "cancelled")
    await worker.stop()
    assert cancelled.finished_at is not None


@pytest.mark.asyncio
async def test_worker_shutdown_drains_running_job(job_store, tmp_path):
    started = asyncio.Event()
    finish = asyncio.Event()

    async def handler(payload, context):
        started.set()
        await finish.wait()

    worker = JobWorker(
        job_store,
        handlers={"drain": handler},
        settings=worker_settings(tmp_path, concurrency=1),
        max_concurrent=1,
        poll_interval=0.005,
    )
    await worker.start()
    async with job_store() as session:
        job = await JobService(session).create(job_type="drain", payload={})

    await asyncio.wait_for(started.wait(), timeout=2)
    stopping = asyncio.create_task(worker.stop())
    await asyncio.sleep(0.02)
    assert not stopping.done()

    finish.set()
    await asyncio.wait_for(stopping, timeout=2)
    completed = await wait_for_status(job_store, job.id, "completed")
    assert completed.status == "completed"


@pytest.mark.asyncio
async def test_restart_recovers_job_from_checkpoint_without_repeating_work(
    job_store,
    tmp_path,
):
    processed = ["document-1"]
    values = ["document-1", "document-2", "document-3"]
    async with job_store() as session:
        job = await JobService(session).create(
            job_type="import",
            payload={"documents": values},
        )
        await session.execute(
            update(Job)
            .where(Job.id == job.id)
            .values(
                status="running",
                attempts=1,
                progress=33,
                checkpoint={"next_index": 1},
            )
        )
        await session.commit()

    async def importer(payload, context):
        start = context.checkpoint["next_index"]
        for index in range(start, len(payload["documents"])):
            await context.raise_if_cancelled()
            processed.append(payload["documents"][index])
            await context.report_progress(
                int((index + 1) / len(payload["documents"]) * 100),
                "Importing",
                checkpoint={"next_index": index + 1},
            )

    worker = JobWorker(
        job_store,
        handlers={"import": importer},
        settings=worker_settings(tmp_path, concurrency=1),
        max_concurrent=1,
        poll_interval=0.005,
    )
    await worker.start()
    completed = await wait_for_status(job_store, job.id, "completed")
    await worker.stop()

    assert processed == values
    assert completed.attempts == 2
    assert completed.checkpoint == {"next_index": 3}


@pytest.mark.asyncio
async def test_worker_limits_concurrency(job_store, tmp_path):
    active = 0
    peak = 0
    two_running = asyncio.Event()

    async def handler(payload, context):
        nonlocal active, peak
        active += 1
        peak = max(peak, active)
        if active == 2:
            two_running.set()
        try:
            await asyncio.wait_for(two_running.wait(), timeout=1)
        finally:
            active -= 1

    worker = JobWorker(
        job_store,
        handlers={"work": handler},
        settings=worker_settings(tmp_path, concurrency=2),
        max_concurrent=2,
        poll_interval=0.005,
    )
    async with job_store() as session:
        service = JobService(session)
        jobs = [
            await service.create(job_type="work", payload={})
            for _ in range(5)
        ]
    await worker.start()

    results = [
        await wait_for_status(job_store, job.id, "completed")
        for job in jobs
    ]
    await worker.stop()

    assert peak == 2
    assert all(job.status == "completed" for job in results)


@pytest.mark.asyncio
async def test_two_workers_cannot_claim_the_same_job(job_store, tmp_path):
    started = asyncio.Event()
    release = asyncio.Event()
    calls = 0

    async def handler(payload, context):
        nonlocal calls
        calls += 1
        started.set()
        await release.wait()

    settings = worker_settings(tmp_path, concurrency=1)
    worker_a = JobWorker(
        job_store,
        handlers={"once": handler},
        settings=settings,
        max_concurrent=1,
        poll_interval=0.005,
    )
    worker_b = JobWorker(
        job_store,
        handlers={"once": handler},
        settings=settings,
        max_concurrent=1,
        poll_interval=0.005,
    )
    await asyncio.gather(worker_a.start(), worker_b.start())
    async with job_store() as session:
        job = await JobService(session).create(job_type="once", payload={})

    await asyncio.wait_for(started.wait(), timeout=2)
    await asyncio.sleep(0.05)
    assert calls == 1
    release.set()

    await wait_for_status(job_store, job.id, "completed")
    await asyncio.gather(worker_a.stop(), worker_b.stop())
    assert calls == 1
