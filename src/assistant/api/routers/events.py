from datetime import datetime

from fastapi import APIRouter, Depends, Header, Request, Response, status
from sqlalchemy.ext.asyncio import AsyncSession

from assistant.api.dependencies import get_session, require_bearer_token
from assistant.api.idempotency import get_existing, save_response
from assistant.schemas.events import (
    EventCreate,
    EventOccurrence,
    EventResponse,
    EventUpdate,
)
from assistant.services.event_service import EventService


router = APIRouter(prefix="/events", tags=["events"])
protected = [Depends(require_bearer_token)]


@router.get("", response_model=list[EventResponse], dependencies=protected)
async def list_events(session: AsyncSession = Depends(get_session)):
    return await EventService(session).list_all()


@router.post("", response_model=EventResponse, status_code=201, dependencies=protected)
async def create_event(
    payload: EventCreate,
    session: AsyncSession = Depends(get_session),
    request: Request = None,
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
):
    existing = await get_existing(
        session,
        key=idempotency_key,
        method="POST",
        path="/api/v1/events",
        payload=payload,
    )
    if existing is not None:
        return existing

    event_data = payload.model_dump()
    event_data["timezone_name"] = event_data.pop("timezone")
    event = await EventService(
        session,
        hooks=request.app.state.hooks,
    ).create(**event_data)
    response_body = EventResponse.model_validate(event).model_dump(mode="json")
    await save_response(
        session,
        key=idempotency_key,
        method="POST",
        path="/api/v1/events",
        payload=payload,
        response_status=201,
        response_body=response_body,
    )
    return response_body


@router.get("/{event_id}", response_model=EventResponse, dependencies=protected)
async def get_event(
    event_id: str,
    session: AsyncSession = Depends(get_session),
):
    return await EventService(session).get(event_id)


@router.put("/{event_id}", response_model=EventResponse, dependencies=protected)
async def update_event(
    event_id: str,
    payload: EventUpdate,
    session: AsyncSession = Depends(get_session),
    request: Request = None,
):
    changes = payload.model_dump(
        exclude={"version"},
        exclude_unset=True,
    )
    return await EventService(
        session,
        hooks=request.app.state.hooks,
    ).update(
        event_id,
        payload.version,
        changes,
    )


@router.delete("/{event_id}", status_code=204, dependencies=protected)
async def delete_event(
    event_id: str,
    session: AsyncSession = Depends(get_session),
    request: Request = None,
):
    await EventService(
        session,
        hooks=request.app.state.hooks,
    ).delete(event_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get(
    "/{event_id}/occurrences",
    response_model=list[EventOccurrence],
    dependencies=protected,
)
async def event_occurrences(
    event_id: str,
    start_at: datetime,
    end_at: datetime,
    session: AsyncSession = Depends(get_session),
):
    event = await EventService(session).get(event_id)
    occurrences = EventService(session).list_occurrences(
        event,
        start_at,
        end_at,
    )
    return occurrences
