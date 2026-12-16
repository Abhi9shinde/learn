from datetime import datetime, timezone
from uuid import uuid4

from sqlalchemy.orm.exc import StaleDataError

from assistant.db.history import snapshot_record
from assistant.db.repositories.note_repository import NoteRepository
from assistant.models.note import Note
from assistant.services.exceptions import (
    ConflictError,
    NotFoundError,
    ValidationError,
)


class NoteService:
    def __init__(self, session):
        self.session = session
        self.repository = NoteRepository(session)

    async def create(
        self,
        *,
        title: str,
        body: str = "",
        tags: list[str] | None = None,
    ) -> Note:
        title = title.strip()
        if not title:
            raise ValidationError("Note title is required.")
        if len(title) > 255:
            raise ValidationError("Note title must be 255 characters or fewer.")

        now = datetime.now(timezone.utc)
        note = Note(
            id=str(uuid4()),
            title=title,
            body=body,
            tags=list(tags or []),
            created_at=now,
            updated_at=now,
            version=1,
        )
        await self.repository.create(note)
        await snapshot_record(self.session, "note", note)
        await self.session.commit()
        return note

    async def get(self, note_id: str) -> Note:
        note = await self.repository.get_by_id(note_id)
        if note is None:
            raise NotFoundError("Note not found.")
        return note

    async def list_all(self) -> list[Note]:
        return await self.repository.list_all()

    async def update(
        self,
        note_id: str,
        expected_version: int,
        changes: dict,
    ) -> Note:
        note = await self.get(note_id)
        if note.version != expected_version:
            raise ConflictError("Note has changed since it was read.")

        allowed = {"title", "body", "tags"}
        unknown = set(changes) - allowed
        if unknown:
            raise ValidationError("Update contains unsupported fields.")

        if "title" in changes:
            title = str(changes["title"]).strip()
            if not title or len(title) > 255:
                raise ValidationError(
                    "Note title must contain 1 to 255 characters."
                )
            changes["title"] = title

        await snapshot_record(self.session, "note", note)
        for name, value in changes.items():
            setattr(note, name, value)
        note.updated_at = datetime.now(timezone.utc)

        try:
            await self.repository.update(note)
            await self.session.commit()
        except StaleDataError as exc:
            await self.session.rollback()
            raise ConflictError("Note has changed since it was read.") from exc
        return note

    async def delete(self, note_id: str) -> None:
        note = await self.get(note_id)
        await snapshot_record(self.session, "note", note)
        await self.repository.delete(note)
        await self.session.commit()
