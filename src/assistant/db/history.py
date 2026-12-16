from datetime import datetime, timezone
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.inspection import inspect as sa_inspect

from assistant.models.conversation import Conversation
from assistant.models.event import Event
from assistant.models.memory import Memory
from assistant.models.message import Message
from assistant.models.note import Note
from assistant.models.record_history import RecordHistory
from assistant.models.task import Task
from assistant.models.workflow import Workflow

RECORD_MODELS = {
    "conversation": Conversation,
    "event": Event,
    "memory": Memory,
    "message": Message,
    "note": Note,
    "task": Task,
    "workflow": Workflow,
}


def _encode(value: Any) -> Any:
    if isinstance(value, datetime):
        return {"__datetime__": value.isoformat()}
    if isinstance(value, list):
        return [_encode(item) for item in value]
    if isinstance(value, dict):
        return {key: _encode(item) for key, item in value.items()}
    return value


def _decode(value: Any) -> Any:
    if isinstance(value, dict):
        if set(value) == {"__datetime__"}:
            return datetime.fromisoformat(value["__datetime__"])
        return {key: _decode(item) for key, item in value.items()}
    if isinstance(value, list):
        return [_decode(item) for item in value]
    return value


def decode_snapshot(snapshot: dict) -> dict:
    """Convert stored datetime markers to datetime values for API responses."""
    return _decode(snapshot)


def record_snapshot(record: Any) -> dict:
    """Capture mapped column values, excluding the primary key."""
    mapper = sa_inspect(type(record))
    primary_keys = {column.key for column in mapper.primary_key}
    return {
        attribute.key: _encode(getattr(record, attribute.key))
        for attribute in mapper.column_attrs
        if attribute.key not in primary_keys and attribute.key != "version"
    }


async def save_snapshot(
    session: AsyncSession,
    record_type: str,
    record_id: str,
    snapshot: dict,
) -> RecordHistory:
    latest = await session.scalar(
        select(RecordHistory.version)
        .where(
            RecordHistory.record_type == record_type,
            RecordHistory.record_id == str(record_id),
        )
        .order_by(RecordHistory.version.desc())
        .limit(1)
    )
    history = RecordHistory(
        record_type=record_type,
        record_id=str(record_id),
        version=(latest or 0) + 1,
        snapshot=snapshot,
        changed_at=datetime.now(timezone.utc),
    )
    session.add(history)
    await session.flush()
    return history


async def snapshot_record(
    session: AsyncSession,
    record_type: str,
    record: Any,
) -> RecordHistory:
    mapper = sa_inspect(type(record))
    primary_key = getattr(record, mapper.primary_key[0].key)
    return await save_snapshot(
        session, record_type, str(primary_key), record_snapshot(record)
    )


async def get_snapshot(
    session: AsyncSession,
    record_type: str,
    record_id: str,
    version: int,
) -> dict | None:
    result = await session.scalar(
        select(RecordHistory).where(
            RecordHistory.record_type == record_type,
            RecordHistory.record_id == str(record_id),
            RecordHistory.version == version,
        )
    )
    return result.snapshot if result else None


async def restore_record(
    session: AsyncSession,
    record_type: str,
    record_id: str,
    version: int,
):
    """Restore a prior state; first preserve the current state as a new version."""
    model = RECORD_MODELS.get(record_type)
    if model is None:
        raise ValueError(f"Unsupported record type: {record_type}")

    record = await session.get(model, record_id)
    if record is None:
        return None

    target = await get_snapshot(session, record_type, str(record_id), version)
    if target is None:
        return None

    await snapshot_record(session, record_type, record)

    primary_keys = {column.key for column in sa_inspect(model).primary_key}
    for key, encoded_value in target.items():
        if key not in primary_keys and key != "version" and hasattr(record, key):
            setattr(record, key, _decode(encoded_value))

    await session.flush()
    return record


async def restore_note(
    session: AsyncSession, note_id: str, version: int
) -> Note | None:
    """Backward-compatible wrapper for the earlier Note-only implementation."""
    return await restore_record(session, "note", note_id, version)
