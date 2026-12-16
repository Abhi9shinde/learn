from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from assistant.api.dependencies import get_session, require_bearer_token
from assistant.db.history import decode_snapshot, record_snapshot
from assistant.schemas.history import (
    HistoryRestoreRequest,
    HistoryRestoreResponse,
    HistoryVersionResponse,
)
from assistant.services.history_service import HistoryService


router = APIRouter(prefix="/history", tags=["history"])
protected = [Depends(require_bearer_token)]


@router.get(
    "/{record_type}/{record_id}",
    response_model=list[HistoryVersionResponse],
    dependencies=protected,
)
async def list_record_history(
    record_type: str,
    record_id: str,
    session: AsyncSession = Depends(get_session),
):
    versions = await HistoryService(session).list_versions(record_type, record_id)
    return [
        HistoryVersionResponse(
            version=item.version,
            changed_at=item.changed_at,
            snapshot=decode_snapshot(item.snapshot),
        )
        for item in versions
    ]


@router.post(
    "/{record_type}/{record_id}/restore",
    response_model=HistoryRestoreResponse,
    dependencies=protected,
)
async def restore_record_version(
    record_type: str,
    record_id: str,
    payload: HistoryRestoreRequest,
    session: AsyncSession = Depends(get_session),
):
    record = await HistoryService(session).restore(
        record_type,
        record_id,
        payload.version,
    )
    return HistoryRestoreResponse(
        record_type=record_type,
        record_id=record_id,
        restored_from_version=payload.version,
        record_version=getattr(record, "version", None),
        snapshot=decode_snapshot(record_snapshot(record)),
    )
