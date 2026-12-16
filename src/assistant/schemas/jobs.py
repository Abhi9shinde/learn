from datetime import datetime
from typing import Any

from pydantic import Field

from assistant.schemas.common import APIModel


class JobCreate(APIModel):
    job_type: str = Field(min_length=1, max_length=100)
    payload: dict[str, Any] = Field(default_factory=dict)


class JobResponse(APIModel):
    id: str
    job_type: str
    status: str
    attempts: int
    max_attempts: int
    progress: int
    progress_message: str | None
    cancel_requested: bool
    error: str | None
    created_at: datetime
    updated_at: datetime
    started_at: datetime | None
    finished_at: datetime | None


class JobProgress(APIModel):
    id: str
    job_type: str
    status: str
    progress: int
    progress_message: str | None
    updated_at: datetime
