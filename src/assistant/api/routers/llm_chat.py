from datetime import datetime, timezone
from uuid import uuid4

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from langchain_core.messages import HumanMessage, SystemMessage, AIMessage

from assistant.api.dependencies import get_session, require_bearer_token
from assistant.models.conversation import Conversation
from assistant.models.message import Message
from assistant.services.llm_gateway import LLMGateway, LLMGatewayError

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
    conversation_id: str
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
    try:
        # Create a new conversation or retrieve the existing one.
        if data.conversation_id:
            conversation = await session.get(Conversation, data.conversation_id)
            if conversation is None:
                raise HTTPException(
                    status_code=404,
                    detail="Conversation not found",
                )
        else:
            conversation = Conversation(id=str(uuid4()))
            session.add(conversation)
            await session.flush()

        # Retrieve previous messages.
        result = await session.scalars(
            select(Message)
            .where(Message.conversation_id == conversation.id)
            .order_by(Message.id)
        )
        history = list(result)

        messages = []
        if data.system_prompt:
            messages.append(SystemMessage(content=data.system_prompt))

        for item in history:
            if item.role == "user":
                messages.append(HumanMessage(content=item.content))
            elif item.role == "assistant":
                messages.append(AIMessage(content=item.content))

        messages.append(HumanMessage(content=data.message))

        # Call the central LLM gateway.
        gateway_result = await LLMGateway(session).invoke(
            messages,
            assistant_type=data.assistant_type,
            conversation_id=conversation.id,
            model_id=data.model_id,
        )

        response_text = (
            gateway_result.content
            if isinstance(gateway_result.content, str)
            else str(gateway_result.content)
        )

        # Persist both messages.
        session.add_all(
            [
                Message(
                    conversation_id=conversation.id,
                    role="user",
                    content=data.message,
                    ts=datetime.now(timezone.utc),
                ),
                Message(
                    conversation_id=conversation.id,
                    role="assistant",
                    content=response_text,
                    ts=datetime.now(timezone.utc),
                ),
            ]
        )

        await session.commit()

        return LLMChatResponse(
            request_id=gateway_result.request_id,
            conversation_id=conversation.id,
            response=response_text,
            provider=gateway_result.provider,
            model_name=gateway_result.model_name,
            input_tokens=gateway_result.input_tokens,
            output_tokens=gateway_result.output_tokens,
            total_cost=gateway_result.total_cost,
        )

    except HTTPException:
        raise
    except LLMGatewayError as exc:
        await session.rollback()
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except Exception:
        await session.rollback()
        raise
