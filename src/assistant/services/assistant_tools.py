from datetime import datetime
from langchain_core.tools import tool

from assistant.services.task_service import TaskService
from assistant.services.event_service import EventService


def build_assistant_tools(session):
    task_service = TaskService(session)
    event_service = EventService(session)

    @tool
    async def list_tasks() -> str:
        """List the user's existing tasks."""
        tasks = await task_service.list_all()
        return str(
            [
                {
                    "id": t.id,
                    "title": t.title,
                    "status": t.status,
                    "priority": t.priority,
                    "due_at": str(t.due_at) if t.due_at else None,
                    "version": t.version,
                }
                for t in tasks
            ]
        )

    @tool
    async def create_task(
        title: str,
        description: str = "",
        priority: str = "medium",
        due_at: str | None = None,
    ) -> str:
        """Create a task. Provide due_at as an ISO datetime with timezone, or omit it."""
        parsed_due_at = datetime.fromisoformat(due_at) if due_at else None
        task = await task_service.create(
            title=title,
            description=description,
            priority=priority,
            due_at=parsed_due_at,
        )
        return f"Created task '{task.title}' with ID {task.id}."

    @tool
    async def update_task(
        task_id: str,
        changes: dict,
    ) -> str:
        """Update a task using its ID. Supported changes: title, description, status, priority, due_at, tags, project, recurrence."""
        task = await task_service.get(task_id)
        updated = await task_service.update(
            task_id,
            expected_version=task.version,
            changes=changes,
        )
        return f"Updated task '{updated.title}'."

    @tool
    async def list_events() -> str:
        """List the user's calendar events."""
        events = await event_service.list_all()
        return str(
            [
                {
                    "id": e.id,
                    "title": e.title,
                    "start_at": str(e.start_at),
                    "end_at": str(e.end_at),
                    "timezone": e.timezone,
                    "version": e.version,
                }
                for e in events
            ]
        )

    @tool
    async def create_event(
        title: str,
        start_at: str,
        end_at: str,
        timezone_name: str,
        location: str | None = None,
        notes: str | None = None,
    ) -> str:
        """Create a calendar event. Datetimes must be ISO strings with timezone information."""
        event = await event_service.create(
            title=title,
            start_at=datetime.fromisoformat(start_at),
            end_at=datetime.fromisoformat(end_at),
            timezone_name=timezone_name,
            location=location,
            notes=notes,
        )
        return f"Created event '{event.title}' with ID {event.id}."

    return {
        "task": [list_tasks, create_task, update_task],
        "calendar": [list_events, create_event],
    }
