from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm.exc import StaleDataError

from assistant.db.history import RECORD_MODELS, restore_record
from assistant.db.repositories.history_repository import HistoryRepository
from assistant.models.record_history import RecordHistory
from assistant.services.exceptions import (
    ConflictError,
    NotFoundError,
    ValidationError,
)


class HistoryService:
    def __init__(self, session: AsyncSession):
        self.session = session
        self.repository = HistoryRepository(session)

    def _validate_record_type(self, record_type: str) -> None:
        if record_type not in RECORD_MODELS:
            raise ValidationError("Unsupported history record type.")

    async def list_versions(
        self,
        record_type: str,
        record_id: str,
    ) -> list[RecordHistory]:
        self._validate_record_type(record_type)
        return await self.repository.get_versions(record_type, record_id)

    async def restore(
        self,
        record_type: str,
        record_id: str,
        version: int,
    ):
        self._validate_record_type(record_type)
        try:
            record = await restore_record(
                self.session,
                record_type,
                record_id,
                version,
            )
            if record is None:
                raise NotFoundError("Record or history version not found.")
            await self.session.commit()
        except StaleDataError as exc:
            await self.session.rollback()
            raise ConflictError(
                "Record changed while its history was being restored."
            ) from exc
        return record
