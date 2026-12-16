from datetime import datetime
from typing import Any

from pydantic import Field

from assistant.schemas.common import APIModel


class HistoryVersionResponse(APIModel):
    version: int
    changed_at: datetime
    snapshot: dict[str, Any]


class HistoryRestoreRequest(APIModel):
    version: int = Field(ge=1)


class HistoryRestoreResponse(APIModel):
    record_type: str
    record_id: str
    restored_from_version: int
    record_version: int | None
    snapshot: dict[str, Any]
