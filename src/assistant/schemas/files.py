from pydantic import Field

from assistant.schemas.common import APIModel


class FileWriteRequest(APIModel):
    path: str = Field(min_length=1)
    content: str
    encoding: str = "utf-8"


class FileContentResponse(APIModel):
    path: str
    content: str
    encoding: str


class FileWriteResponse(APIModel):
    path: str


class FileListItem(APIModel):
    name: str
    path: str
    is_directory: bool
