import asyncio
import json

from fastapi import APIRouter, Depends, Request, status
from fastapi.responses import StreamingResponse
from sqlalchemy.ext.asyncio import AsyncSession

from assistant.api.dependencies import get_session, require_bearer_token
from assistant.schemas.jobs import JobCreate, JobProgress, JobResponse
from assistant.services.exceptions import ValidationError
from assistant.services.job_service import JobService


router = APIRouter(prefix="/jobs", tags=["jobs"])
protected = [Depends(require_bearer_token)]


@router.post(
    "",
    response_model=JobResponse,
    status_code=status.HTTP_202_ACCEPTED,
    dependencies=protected,
)
async def create_job(
    payload: JobCreate,
    request: Request,
    session: AsyncSession = Depends(get_session),
):
    if payload.job_type not in request.app.state.job_worker.handlers:
        raise ValidationError("No handler is registered for this job type.")
    return await JobService(session).create(
        job_type=payload.job_type,
        payload=payload.payload,
    )


@router.get("", response_model=list[JobResponse], dependencies=protected)
async def list_jobs(session: AsyncSession = Depends(get_session)):
    return await JobService(session).list_recent()


@router.get(
    "/progress",
    dependencies=protected,
)
async def stream_job_progress(request: Request):
    return StreamingResponse(
        _progress_events(request),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache"},
    )


async def _progress_events(request: Request):
    session_factory = request.app.state.session_factory
    last_state: dict[str, tuple] = {}

    while not await request.is_disconnected():
        async with session_factory() as session:
            jobs = await JobService(session).list_recent()

        current_state = {}
        for job in reversed(jobs):
            state = (
                job.status,
                job.progress,
                job.progress_message,
                job.cancel_requested,
                job.updated_at,
            )
            current_state[job.id] = state
            if last_state.get(job.id) == state:
                continue
            payload = JobProgress.model_validate(job).model_dump(mode="json")
            yield f"data: {json.dumps(payload, separators=(',', ':'))}\n\n"

        last_state = current_state
        await asyncio.sleep(0.5)


@router.get(
    "/{job_id}",
    response_model=JobResponse,
    dependencies=protected,
)
async def get_job(
    job_id: str,
    session: AsyncSession = Depends(get_session),
):
    return await JobService(session).get(job_id)


@router.post(
    "/{job_id}/cancel",
    response_model=JobResponse,
    dependencies=protected,
)
async def cancel_job(
    job_id: str,
    session: AsyncSession = Depends(get_session),
):
    return await JobService(session).cancel(job_id)
