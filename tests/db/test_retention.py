from datetime import datetime, timedelta, timezone

import pytest

from assistant.db.retention import delete_expired_history
from assistant.models.record_history import RecordHistory


@pytest.mark.asyncio
async def test_delete_expired_history_removes_only_old_snapshots(session):
    now = datetime(2026, 12, 16, tzinfo=timezone.utc)

    old_entry = RecordHistory(
        record_type="note",
        record_id="n1",
        version=1,
        snapshot={"title": "Old snapshot"},
        changed_at=now - timedelta(days=400),
    )
    recent_entry = RecordHistory(
        record_type="note",
        record_id="n1",
        version=2,
        snapshot={"title": "Recent snapshot"},
        changed_at=now - timedelta(days=10),
    )

    session.add_all([old_entry, recent_entry])
    await session.commit()

    old_id = old_entry.id
    recent_id = recent_entry.id

    deleted_count = await delete_expired_history(session, now=now, retention_days=365)
    await session.commit()

    assert deleted_count == 1
    assert await session.get(RecordHistory, old_id) is None
    assert await session.get(RecordHistory, recent_id) is not None


@pytest.mark.asyncio
async def test_delete_expired_history_rejects_invalid_retention_days(session):
    with pytest.raises(ValueError, match="at least 1"):
        await delete_expired_history(session, retention_days=0)
