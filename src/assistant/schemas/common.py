from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field


class APIModel(BaseModel):
    model_config = ConfigDict(from_attributes=True)


class ErrorDetails(APIModel):
    code: str
    message: str
    details: dict | list | None = None
    request_id: str | None = None
