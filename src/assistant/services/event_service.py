from calendar import monthrange
from datetime import datetime, timedelta, timezone
from uuid import uuid4
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from sqlalchemy.orm.exc import StaleDataError

from assistant.db.history import snapshot_record
from assistant.db.repositories.event_repository import EventRepository
from assistant.models.event import Event
from assistant.services.exceptions import (
    ConflictError,
    NotFoundError,
    ValidationError,
)


class EventService:
    def __init__(self, session, hooks=None):
        self.session = session
        self.repository = EventRepository(session)
        self.hooks = hooks

    def _timezone(self, name: str) -> ZoneInfo:
        try:
            return ZoneInfo(name)
        except ZoneInfoNotFoundError as exc:
            raise ValidationError("Unknown event timezone.") from exc

    def _validate_datetimes(
        self,
        start_at: datetime,
        end_at: datetime,
    ) -> None:
        if start_at.tzinfo is None or end_at.tzinfo is None:
            raise ValidationError(
                "Event start_at and end_at must include timezone information."
            )
        if end_at <= start_at:
            raise ValidationError("Event end_at must be after start_at.")

    def _normalize_recurrence(
        self,
        recurrence: dict | None,
    ) -> dict | None:
        if recurrence is None:
            return None
        if not isinstance(recurrence, dict):
            raise ValidationError("Event recurrence must be an object.")

        frequency = recurrence.get("frequency")
        if frequency not in {"daily", "weekly", "monthly", "yearly"}:
            raise ValidationError("Invalid recurrence frequency.")

        interval = recurrence.get("interval", 1)
        if not isinstance(interval, int) or isinstance(interval, bool) or interval < 1:
            raise ValidationError("Recurrence interval must be a positive integer.")

        normalized = dict(recurrence)
        normalized["frequency"] = frequency
        normalized["interval"] = interval

        exceptions = normalized.get("exceptions", [])
        if not isinstance(exceptions, list):
            raise ValidationError("Recurrence exceptions must be a list.")

        normalized_exceptions = []
        for value in exceptions:
            if isinstance(value, datetime):
                normalized_exceptions.append(value.isoformat())
            elif isinstance(value, str):
                parsed = datetime.fromisoformat(value)
                if parsed.tzinfo is None:
                    raise ValidationError(
                        "Recurrence exception datetimes must be timezone-aware."
                    )
                normalized_exceptions.append(parsed.isoformat())
            else:
                raise ValidationError(
                    "Recurrence exceptions must be datetime strings."
                )
        normalized["exceptions"] = normalized_exceptions

        until = normalized.get("until")
        if isinstance(until, datetime):
            if until.tzinfo is None:
                raise ValidationError("Recurrence until must be timezone-aware.")
            normalized["until"] = until.isoformat()

        return normalized

    async def create(
        self,
        *,
        title: str,
        start_at: datetime,
        end_at: datetime,
        timezone_name: str,
        location: str | None = None,
        attendees: list[str] | None = None,
        recurrence: dict | None = None,
        notes: str | None = None,
    ) -> Event:
        title = title.strip()
        if not title:
            raise ValidationError("Event title is required.")
        if len(title) > 255:
            raise ValidationError("Event title must be 255 characters or fewer.")

        self._timezone(timezone_name)
        self._validate_datetimes(start_at, end_at)
        recurrence = self._normalize_recurrence(recurrence)

        event = Event(
            id=str(uuid4()),
            title=title,
            start_at=start_at,
            end_at=end_at,
            timezone=timezone_name,
            location=location,
            attendees=list(attendees or []),
            recurrence=recurrence,
            notes=notes,
            version=1,
        )
        await self.repository.create(event)
        await snapshot_record(self.session, "event", event)
        await self.session.commit()
        if self.hooks is not None:
            self.hooks.emit(
                record_type="event",
                action="created",
                record_id=event.id,
                version=event.version,
            )
        return event

    async def get(self, event_id: str) -> Event:
        event = await self.repository.get_by_id(event_id)
        if event is None:
            raise NotFoundError("Event not found.")
        return event

    async def list_all(self) -> list[Event]:
        return await self.repository.list_all()

    async def update(
        self,
        event_id: str,
        expected_version: int,
        changes: dict,
    ) -> Event:
        event = await self.get(event_id)
        if event.version != expected_version:
            raise ConflictError("Event has changed since it was read.")

        allowed = {
            "title",
            "start_at",
            "end_at",
            "timezone",
            "location",
            "attendees",
            "recurrence",
            "notes",
        }
        unknown = set(changes) - allowed
        if unknown:
            raise ValidationError("Update contains unsupported fields.")

        if "title" in changes:
            title = str(changes["title"]).strip()
            if not title or len(title) > 255:
                raise ValidationError(
                    "Event title must contain 1 to 255 characters."
                )
            changes["title"] = title

        timezone_name = changes.get("timezone", event.timezone)
        self._timezone(timezone_name)
        start_at = changes.get("start_at", event.start_at)
        end_at = changes.get("end_at", event.end_at)
        self._validate_datetimes(start_at, end_at)
        if "recurrence" in changes:
            changes["recurrence"] = self._normalize_recurrence(
                changes["recurrence"]
            )

        await snapshot_record(self.session, "event", event)
        for name, value in changes.items():
            setattr(event, name, value)

        try:
            await self.repository.update(event)
            await self.session.commit()
        except StaleDataError as exc:
            await self.session.rollback()
            raise ConflictError("Event has changed since it was read.") from exc
        if self.hooks is not None:
            self.hooks.emit(
                record_type="event",
                action="updated",
                record_id=event.id,
                version=event.version,
            )
        return event

    async def delete(self, event_id: str) -> None:
        event = await self.get(event_id)
        await snapshot_record(self.session, "event", event)
        await self.repository.delete(event)
        await self.session.commit()
        if self.hooks is not None:
            self.hooks.emit(
                record_type="event",
                action="deleted",
                record_id=event.id,
                version=event.version,
            )

    def _add_month(self, value: datetime, months: int) -> datetime:
        month_index = value.year * 12 + value.month - 1 + months
        year, month_zero = divmod(month_index, 12)
        month = month_zero + 1
        day = min(value.day, monthrange(year, month)[1])
        return value.replace(year=year, month=month, day=day)

    def list_occurrences(
        self,
        event: Event,
        range_start: datetime,
        range_end: datetime,
    ) -> list[dict]:
        if range_start.tzinfo is None or range_end.tzinfo is None:
            raise ValidationError(
                "Occurrence range datetimes must include timezone information."
            )
        if range_end < range_start:
            raise ValidationError("Occurrence range end must not precede its start.")

        zone = self._timezone(event.timezone)
        start = event.start_at.astimezone(zone)
        end = event.end_at.astimezone(zone)
        duration = end - start

        recurrence = event.recurrence
        if recurrence is None:
            candidates = [(start, start + duration)]
        else:
            frequency = recurrence["frequency"]
            interval = recurrence["interval"]
            candidates = []
            current_start = start

            until = recurrence.get("until")
            until_value = None
            if until:
                until_value = datetime.fromisoformat(until).astimezone(zone)

            while current_start <= range_end.astimezone(zone):
                if until_value is not None and current_start > until_value:
                    break
                candidates.append(
                    (current_start, current_start + duration)
                )

                if current_start > range_end.astimezone(zone):
                    break
                if frequency == "daily":
                    current_start += timedelta(days=interval)
                elif frequency == "weekly":
                    current_start += timedelta(days=7 * interval)
                elif frequency == "monthly":
                    current_start = self._add_month(
                        current_start,
                        interval,
                    )
                else:
                    current_start = self._add_month(
                        current_start,
                        12 * interval,
                    )

        exceptions = set(recurrence.get("exceptions", [])) if recurrence else set()
        occurrences = []
        for occurrence_start, occurrence_end in candidates:
            if occurrence_end < range_start.astimezone(zone):
                continue
            if occurrence_start > range_end.astimezone(zone):
                continue
            if occurrence_start.isoformat() in exceptions:
                continue
            occurrences.append(
                {
                    "start_at": occurrence_start,
                    "end_at": occurrence_end,
                    "timezone": event.timezone,
                    "event_id": event.id,
                }
            )
        return occurrences
