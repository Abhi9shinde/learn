from datetime import datetime
from typing import Literal

from pydantic import Field, field_validator

from assistant.schemas.common import APIModel


class TaskCreate(APIModel):
    title: str = Field(min_length=1, max_length=255)
    description: str = ""
    status: Literal["open", "in_progress", "completed", "cancelled"] = "open"
    priority: Literal["low", "medium", "high"] = "medium"
    due_at: datetime | None = None
    tags: list[str] = Field(default_factory=list)
    project: str | None = None
    recurrence: str | None = None

    @field_validator("due_at")
    @classmethod
    def due_at_must_be_timezone_aware(cls, value: datetime | None):
        if value is not None and value.tzinfo is None:
            raise ValueError("due_at must include timezone information")
        return value


class TaskUpdate(APIModel):
    version: int = Field(ge=1)
    title: str | None = Field(default=None, min_length=1, max_length=255)
    description: str | None = None
    status: Literal["open", "in_progress", "completed", "cancelled"] | None = None
    priority: Literal["low", "medium", "high"] | None = None
    due_at: datetime | None = None
    tags: list[str] | None = None
    project: str | None = None
    recurrence: str | None = None

    @field_validator("due_at")
    @classmethod
    def due_at_must_be_timezone_aware(cls, value: datetime | None):
        if value is not None and value.tzinfo is None:
            raise ValueError("due_at must include timezone information")
        return value


class TaskResponse(APIModel):
    id: str
    title: str
    description: str
    status: str
    priority: str
    due_at: datetime | None
    tags: list[str]
    project: str | None
    recurrence: str | None
    created_at: datetime
    updated_at: datetime
    version: int
