from datetime import datetime, timezone
from uuid import uuid4

from sqlalchemy.orm.exc import StaleDataError

from assistant.db.history import snapshot_record
from assistant.db.repositories.task_repository import TaskRepository
from assistant.models.task import Task
from assistant.services.exceptions import (
    ConflictError,
    NotFoundError,
    ValidationError,
)


ALLOWED_STATUSES = {"open", "in_progress", "completed", "cancelled"}
ALLOWED_PRIORITIES = {"low", "medium", "high"}


class TaskService:
    def __init__(self, session, hooks=None):
        self.session = session
        self.repository = TaskRepository(session)
        self.hooks = hooks

    async def create(
        self,
        *,
        title: str,
        description: str = "",
        status: str = "open",
        priority: str = "medium",
        due_at: datetime | None = None,
        tags: list[str] | None = None,
        project: str | None = None,
        recurrence: str | None = None,
    ) -> Task:
        title = title.strip()
        if not title:
            raise ValidationError("Task title is required.")
        if len(title) > 255:
            raise ValidationError("Task title must be 255 characters or fewer.")
        if status not in ALLOWED_STATUSES:
            raise ValidationError("Invalid task status.")
        if priority not in ALLOWED_PRIORITIES:
            raise ValidationError("Invalid task priority.")
        if due_at is not None and due_at.tzinfo is None:
            raise ValidationError("Task due_at must include timezone information.")

        now = datetime.now(timezone.utc)
        task = Task(
            id=str(uuid4()),
            title=title,
            description=description,
            status=status,
            priority=priority,
            due_at=due_at,
            tags=list(tags or []),
            project=project,
            recurrence=recurrence,
            created_at=now,
            updated_at=now,
            version=1,
        )
        await self.repository.create(task)
        await snapshot_record(self.session, "task", task)
        await self.session.commit()
        if self.hooks is not None:
            self.hooks.emit(
                record_type="task",
                action="created",
                record_id=task.id,
                version=task.version,
            )
        return task

    async def get(self, task_id: str) -> Task:
        task = await self.repository.get_by_id(task_id)
        if task is None:
            raise NotFoundError("Task not found.")
        return task

    async def list_all(self) -> list[Task]:
        return await self.repository.list_all()

    async def update(
        self,
        task_id: str,
        expected_version: int,
        changes: dict,
    ) -> Task:
        task = await self.get(task_id)
        if task.version != expected_version:
            raise ConflictError("Task has changed since it was read.")

        allowed = {
            "title",
            "description",
            "status",
            "priority",
            "due_at",
            "tags",
            "project",
            "recurrence",
        }
        unknown = set(changes) - allowed
        if unknown:
            raise ValidationError("Update contains unsupported fields.")

        if "title" in changes:
            title = str(changes["title"]).strip()
            if not title or len(title) > 255:
                raise ValidationError(
                    "Task title must contain 1 to 255 characters."
                )
            changes["title"] = title
        if "status" in changes and changes["status"] not in ALLOWED_STATUSES:
            raise ValidationError("Invalid task status.")
        if "priority" in changes and changes["priority"] not in ALLOWED_PRIORITIES:
            raise ValidationError("Invalid task priority.")
        if "due_at" in changes:
            due_at = changes["due_at"]
            if due_at is not None and due_at.tzinfo is None:
                raise ValidationError(
                    "Task due_at must include timezone information."
                )

        await snapshot_record(self.session, "task", task)
        for name, value in changes.items():
            setattr(task, name, value)
        task.updated_at = datetime.now(timezone.utc)

        try:
            await self.repository.update(task)
            await self.session.commit()
        except StaleDataError as exc:
            await self.session.rollback()
            raise ConflictError("Task has changed since it was read.") from exc
        if self.hooks is not None:
            self.hooks.emit(
                record_type="task",
                action="updated",
                record_id=task.id,
                version=task.version,
            )
        return task

    async def delete(self, task_id: str) -> None:
        task = await self.get(task_id)
        await snapshot_record(self.session, "task", task)
        await self.repository.delete(task)
        await self.session.commit()
        if self.hooks is not None:
            self.hooks.emit(
                record_type="task",
                action="deleted",
                record_id=task.id,
                version=task.version,
            )
