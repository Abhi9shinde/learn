from fastapi import APIRouter, Depends, Header, Response, status
from sqlalchemy.ext.asyncio import AsyncSession

from assistant.api.dependencies import get_session, require_bearer_token
from assistant.api.idempotency import get_existing, save_response
from assistant.schemas.notes import NoteCreate, NoteResponse, NoteUpdate
from assistant.services.note_service import NoteService


router = APIRouter(prefix="/notes", tags=["notes"])
protected = [Depends(require_bearer_token)]


@router.get("", response_model=list[NoteResponse], dependencies=protected)
async def list_notes(session: AsyncSession = Depends(get_session)):
    return await NoteService(session).list_all()


@router.post("", response_model=NoteResponse, status_code=201, dependencies=protected)
async def create_note(
    payload: NoteCreate,
    session: AsyncSession = Depends(get_session),
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
):
    existing = await get_existing(
        session,
        key=idempotency_key,
        method="POST",
        path="/api/v1/notes",
        payload=payload,
    )
    if existing is not None:
        return existing

    note = await NoteService(session).create(**payload.model_dump())
    response_body = NoteResponse.model_validate(note).model_dump(mode="json")
    await save_response(
        session,
        key=idempotency_key,
        method="POST",
        path="/api/v1/notes",
        payload=payload,
        response_status=201,
        response_body=response_body,
    )
    return response_body


@router.get("/{note_id}", response_model=NoteResponse, dependencies=protected)
async def get_note(
    note_id: str,
    session: AsyncSession = Depends(get_session),
):
    return await NoteService(session).get(note_id)


@router.put("/{note_id}", response_model=NoteResponse, dependencies=protected)
async def update_note(
    note_id: str,
    payload: NoteUpdate,
    session: AsyncSession = Depends(get_session),
):
    changes = payload.model_dump(
        exclude={"version"},
        exclude_unset=True,
    )
    return await NoteService(session).update(
        note_id,
        payload.version,
        changes,
    )


@router.delete("/{note_id}", status_code=204, dependencies=protected)
async def delete_note(
    note_id: str,
    session: AsyncSession = Depends(get_session),
):
    await NoteService(session).delete(note_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
