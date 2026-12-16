from fastapi import APIRouter, Depends, Header, Request, Response, status
from sqlalchemy.ext.asyncio import AsyncSession

from assistant.api.dependencies import get_session, require_bearer_token
from assistant.api.idempotency import get_existing, save_response
from assistant.schemas.tasks import TaskCreate, TaskResponse, TaskUpdate
from assistant.services.task_service import TaskService


router = APIRouter(prefix="/tasks", tags=["tasks"])
protected = [Depends(require_bearer_token)]


@router.get("", response_model=list[TaskResponse], dependencies=protected)
async def list_tasks(session: AsyncSession = Depends(get_session)):
    return await TaskService(session).list_all()


@router.post("", response_model=TaskResponse, status_code=201, dependencies=protected)
async def create_task(
    payload: TaskCreate,
    session: AsyncSession = Depends(get_session),
    request: Request = None,
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
):
    existing = await get_existing(
        session,
        key=idempotency_key,
        method="POST",
        path="/api/v1/tasks",
        payload=payload,
    )
    if existing is not None:
        return existing

    task = await TaskService(
        session,
        hooks=request.app.state.hooks,
    ).create(**payload.model_dump())
    response_body = TaskResponse.model_validate(task).model_dump(mode="json")
    await save_response(
        session,
        key=idempotency_key,
        method="POST",
        path="/api/v1/tasks",
        payload=payload,
        response_status=201,
        response_body=response_body,
    )
    return response_body


@router.get("/{task_id}", response_model=TaskResponse, dependencies=protected)
async def get_task(
    task_id: str,
    session: AsyncSession = Depends(get_session),
):
    return await TaskService(session).get(task_id)


@router.put("/{task_id}", response_model=TaskResponse, dependencies=protected)
async def update_task(
    task_id: str,
    payload: TaskUpdate,
    session: AsyncSession = Depends(get_session),
    request: Request = None,
):
    changes = payload.model_dump(
        exclude={"version"},
        exclude_unset=True,
    )
    task = await TaskService(
        session,
        hooks=request.app.state.hooks,
    ).update(
        task_id,
        payload.version,
        changes,
    )
    return task


@router.delete("/{task_id}", status_code=204, dependencies=protected)
async def delete_task(
    task_id: str,
    session: AsyncSession = Depends(get_session),
    request: Request = None,
):
    await TaskService(
        session,
        hooks=request.app.state.hooks,
    ).delete(task_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
