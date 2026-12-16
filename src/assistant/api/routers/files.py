from fastapi import APIRouter, Depends, Header, Request, Response, status

from assistant.api.dependencies import get_session, require_bearer_token
from assistant.api.idempotency import get_existing, save_response
from assistant.schemas.files import (
    FileContentResponse,
    FileListItem,
    FileWriteRequest,
    FileWriteResponse,
)
from assistant.services.file_service import FileService


router = APIRouter(prefix="/files", tags=["files"])
protected = [Depends(require_bearer_token)]


def file_service(request) -> FileService:
    return FileService(request.app.state.settings.permitted_folders)


@router.get("/read", response_model=FileContentResponse, dependencies=protected)
async def read_file(
    path: str,
    request: Request,
):
    encoding = "utf-8"
    content = file_service(request).read_text(path, encoding)
    resolved = file_service(request).access.resolve(path)
    return {
        "path": str(resolved),
        "content": content,
        "encoding": encoding,
    }


@router.post("/write", response_model=FileWriteResponse, status_code=201, dependencies=protected)
async def write_file(
    payload: FileWriteRequest,
    request: Request,
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
):
    session = None
    if idempotency_key is not None:
        from sqlalchemy.ext.asyncio import AsyncSession

        session_factory = request.app.state.session_factory
        async with session_factory() as session:
            existing = await get_existing(
                session,
                key=idempotency_key,
                method="POST",
                path="/api/v1/files/write",
                payload=payload,
            )
            if existing is not None:
                return existing

            resolved = file_service(request).write_text(
                payload.path,
                payload.content,
                payload.encoding,
            )
            response_body = {"path": str(resolved)}
            await save_response(
                session,
                key=idempotency_key,
                method="POST",
                path="/api/v1/files/write",
                payload=payload,
                response_status=201,
                response_body=response_body,
            )
            return response_body

    resolved = file_service(request).write_text(
        payload.path,
        payload.content,
        payload.encoding,
    )
    return {"path": str(resolved)}


@router.get("/list", response_model=list[FileListItem], dependencies=protected)
async def list_files(
    path: str,
    request: Request,
):
    return file_service(request).list_directory(path)


@router.delete("", status_code=204, dependencies=protected)
async def delete_file(
    path: str,
    request: Request,
):
    file_service(request).delete_file(path)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
