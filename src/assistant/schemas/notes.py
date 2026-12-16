from datetime import datetime

from pydantic import Field

from assistant.schemas.common import APIModel


class NoteCreate(APIModel):
    title: str = Field(min_length=1, max_length=255)
    body: str = ""
    tags: list[str] = Field(default_factory=list)


class NoteUpdate(APIModel):
    version: int = Field(ge=1)
    title: str | None = Field(default=None, min_length=1, max_length=255)
    body: str | None = None
    tags: list[str] | None = None


class NoteResponse(APIModel):
    id: str
    title: str
    body: str
    tags: list[str]
    created_at: datetime
    updated_at: datetime
    version: int
