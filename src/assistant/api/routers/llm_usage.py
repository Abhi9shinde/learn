from datetime import datetime

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from assistant.api.dependencies import get_session, require_bearer_token
from assistant.models.llm_usage import LLMUsage

router = APIRouter(
    prefix="/llm/usage",
    tags=["llm-usage"],
    dependencies=[Depends(require_bearer_token)],
)


class UsageRecordResponse(BaseModel):
    id: int
    request_id: str
    conversation_id: str | None
    assistant_type: str
    provider: str
    model_name: str
    attempt_number: int
    success: bool
    input_tokens: int
    output_tokens: int
    input_cost: float
    output_cost: float
    total_cost: float
    duration_ms: int
    error: str | None
    created_at: datetime

    model_config = {"from_attributes": True}


class UsageSummaryResponse(BaseModel):
    total_requests: int
    successful_requests: int
    failed_requests: int
    total_input_tokens: int
    total_output_tokens: int
    total_tokens: int
    total_cost: float


@router.get("", response_model=list[UsageRecordResponse])
async def list_usage(
    conversation_id: str | None = None,
    assistant_type: str | None = None,
    provider: str | None = None,
    start_date: datetime | None = None,
    end_date: datetime | None = None,
    limit: int = Query(default=100, ge=1, le=500),
    session: AsyncSession = Depends(get_session),
):
    query = select(LLMUsage)

    if conversation_id:
        query = query.where(LLMUsage.conversation_id == conversation_id)

    if assistant_type:
        query = query.where(LLMUsage.assistant_type == assistant_type)

    if provider:
        query = query.where(LLMUsage.provider == provider.lower())

    if start_date:
        query = query.where(LLMUsage.created_at >= start_date)

    if end_date:
        query = query.where(LLMUsage.created_at <= end_date)

    query = query.order_by(LLMUsage.created_at.desc()).limit(limit)

    result = await session.scalars(query)

    return list(result)


@router.get("/summary", response_model=UsageSummaryResponse)
async def usage_summary(
    conversation_id: str | None = None,
    assistant_type: str | None = None,
    provider: str | None = None,
    start_date: datetime | None = None,
    end_date: datetime | None = None,
    session: AsyncSession = Depends(get_session),
):
    query = select(
        func.count(LLMUsage.id),
        func.sum(func.cast(LLMUsage.success, type_=None)),
        func.sum(LLMUsage.input_tokens),
        func.sum(LLMUsage.output_tokens),
        func.sum(LLMUsage.total_cost),
    )

    if conversation_id:
        query = query.where(LLMUsage.conversation_id == conversation_id)

    if assistant_type:
        query = query.where(LLMUsage.assistant_type == assistant_type)

    if provider:
        query = query.where(LLMUsage.provider == provider.lower())

    if start_date:
        query = query.where(LLMUsage.created_at >= start_date)

    if end_date:
        query = query.where(LLMUsage.created_at <= end_date)

    result = await session.execute(query)
    row = result.one()

    total_requests = row[0] or 0
    successful_requests = await session.scalar(
        select(func.count(LLMUsage.id)).where(
            LLMUsage.success.is_(True),
            *([LLMUsage.conversation_id == conversation_id] if conversation_id else []),
            *([LLMUsage.assistant_type == assistant_type] if assistant_type else []),
            *([LLMUsage.provider == provider.lower()] if provider else []),
            *([LLMUsage.created_at >= start_date] if start_date else []),
            *([LLMUsage.created_at <= end_date] if end_date else []),
        )
    )

    return UsageSummaryResponse(
        total_requests=total_requests,
        successful_requests=successful_requests or 0,
        failed_requests=total_requests - (successful_requests or 0),
        total_input_tokens=row[2] or 0,
        total_output_tokens=row[3] or 0,
        total_tokens=(row[2] or 0) + (row[3] or 0),
        total_cost=row[4] or 0.0,
    )
