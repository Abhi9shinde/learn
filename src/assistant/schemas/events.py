from datetime import datetime
from typing import Any

from pydantic import Field, field_validator

from assistant.schemas.common import APIModel


class EventCreate(APIModel):
    title: str = Field(min_length=1, max_length=255)
    start_at: datetime
    end_at: datetime
    timezone: str = Field(min_length=1, max_length=64)
    location: str | None = None
    attendees: list[str] = Field(default_factory=list)
    recurrence: dict[str, Any] | None = None
    notes: str | None = None

    @field_validator("start_at", "end_at")
    @classmethod
    def datetimes_must_be_timezone_aware(cls, value: datetime):
        if value.tzinfo is None:
            raise ValueError("event datetimes must include timezone information")
        return value


class EventUpdate(APIModel):
    version: int = Field(ge=1)
    title: str | None = Field(default=None, min_length=1, max_length=255)
    start_at: datetime | None = None
    end_at: datetime | None = None
    timezone: str | None = Field(default=None, min_length=1, max_length=64)
    location: str | None = None
    attendees: list[str] | None = None
    recurrence: dict[str, Any] | None = None
    notes: str | None = None

    @field_validator("start_at", "end_at")
    @classmethod
    def datetimes_must_be_timezone_aware(cls, value: datetime | None):
        if value is not None and value.tzinfo is None:
            raise ValueError("event datetimes must include timezone information")
        return value


class EventResponse(APIModel):
    id: str
    title: str
    start_at: datetime
    end_at: datetime
    timezone: str
    location: str | None
    attendees: list[str]
    recurrence: dict[str, Any] | None
    notes: str | None
    version: int


class EventOccurrence(APIModel):
    event_id: str
    start_at: datetime
    end_at: datetime
    timezone: str
