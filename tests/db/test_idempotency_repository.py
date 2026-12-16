from datetime import datetime, timezone

import pytest
from sqlalchemy.exc import IntegrityError

from assistant.db.repositories.idempotency_repository import (
    IdempotencyRepository,
)
from assistant.models.idempotency import IdempotencyRecord


def make_record(
    *,
    key: str,
    request_hash: str,
    response_status: int = 201,
) -> IdempotencyRecord:
    return IdempotencyRecord(
        key=key,
        method="POST",
        path="/api/v1/tasks",
        request_hash=request_hash,
        response_status=response_status,
        response_body={"id": "task-1"},
        created_at=datetime.now(timezone.utc),
    )


@pytest.mark.asyncio
async def test_idempotency_record_can_be_reused_for_lookup(session):
    repository = IdempotencyRepository(session)
    record = make_record(key="retry-1", request_hash="abc123")

    await repository.create(record)
    await session.commit()

    found = await repository.get(
        "retry-1",
        "POST",
        "/api/v1/tasks",
    )

    assert found is not None
    assert found.request_hash == "abc123"
    assert found.response_status == 201


@pytest.mark.asyncio
async def test_idempotency_key_cannot_store_duplicate_request(session):
    repository = IdempotencyRepository(session)

    await repository.create(make_record(key="retry-2", request_hash="abc"))
    await session.commit()

    with pytest.raises(IntegrityError):
        await repository.create(make_record(key="retry-2", request_hash="def"))
