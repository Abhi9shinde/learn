import hashlib
import json
from datetime import datetime, timezone

from fastapi import HTTPException, status
from pydantic import BaseModel

from assistant.db.repositories.idempotency_repository import (
    IdempotencyRepository,
)
from assistant.models.idempotency import IdempotencyRecord


def request_hash(payload: BaseModel) -> str:
    encoded = payload.model_dump_json(
        exclude_unset=False,
    ).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


async def get_existing(
    session,
    *,
    key: str | None,
    method: str,
    path: str,
    payload: BaseModel,
) -> dict | None:
    if key is None:
        return None
    if not 1 <= len(key) <= 255:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Idempotency-Key must contain 1 to 255 characters.",
        )

    repository = IdempotencyRepository(session)
    existing = await repository.get(key, method, path)
    if existing is None:
        return None

    incoming_hash = request_hash(payload)
    if existing.request_hash != incoming_hash:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="This idempotency key was used with different request data.",
        )
    return existing.response_body


async def save_response(
    session,
    *,
    key: str | None,
    method: str,
    path: str,
    payload: BaseModel,
    response_status: int,
    response_body: dict,
) -> None:
    if key is None:
        return
    record = IdempotencyRecord(
        key=key,
        method=method,
        path=path,
        request_hash=request_hash(payload),
        response_status=response_status,
        response_body=response_body,
        created_at=datetime.now(timezone.utc),
    )
    await IdempotencyRepository(session).create(record)
    await session.commit()
