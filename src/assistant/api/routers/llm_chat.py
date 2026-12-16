from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from langchain_core.messages import HumanMessage, SystemMessage

from assistant.api.dependencies import get_session, require_bearer_token
from assistant.services.llm_gateway import (
    LLMGateway,
    LLMGatewayError,
)

router = APIRouter(
    prefix="/llm",
    tags=["llm"],
    dependencies=[Depends(require_bearer_token)],
)


class LLMChatRequest(BaseModel):
    message: str = Field(min_length=1)
    system_prompt: str | None = None
    assistant_type: str = "general"
    conversation_id: str | None = None
    model_id: int | None = None


class LLMChatResponse(BaseModel):
    request_id: str
    response: str
    provider: str
    model_name: str
    input_tokens: int
    output_tokens: int
    total_cost: float


@router.post("/chat", response_model=LLMChatResponse)
async def chat(
    data: LLMChatRequest,
    session: AsyncSession = Depends(get_session),
):
    messages = []

    if data.system_prompt:
        messages.append(SystemMessage(content=data.system_prompt))

    messages.append(HumanMessage(content=data.message))

    try:
        result = await LLMGateway(session).invoke(
            messages,
            assistant_type=data.assistant_type,
            conversation_id=data.conversation_id,
            model_id=data.model_id,
        )
    except LLMGatewayError as exc:
        raise HTTPException(
            status_code=503,
            detail=str(exc),
        ) from exc

    response_text = (
        result.content if isinstance(result.content, str) else str(result.content)
    )

    return LLMChatResponse(
        request_id=result.request_id,
        response=response_text,
        provider=result.provider,
        model_name=result.model_name,
        input_tokens=result.input_tokens,
        output_tokens=result.output_tokens,
        total_cost=result.total_cost,
    )
