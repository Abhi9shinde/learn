from datetime import datetime, timedelta, timezone

from sqlalchemy import delete
from sqlalchemy.ext.asyncio import AsyncSession

from assistant.models.record_history import RecordHistory

HISTORY_RETENTION_DAYS = 365


async def delete_expired_history(
    session: AsyncSession,
    *,
    now: datetime | None = None,
    retention_days: int = HISTORY_RETENTION_DAYS,
) -> int:
    if retention_days < 1:
        raise ValueError("retention_days must be at least 1")
    current = now or datetime.now(timezone.utc)
    cutoff = current - timedelta(days=retention_days)
    result = await session.execute(
        delete(RecordHistory).where(RecordHistory.changed_at < cutoff)
    )
    return result.rowcount or 0
