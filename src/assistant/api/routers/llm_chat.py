from datetime import datetime, timezone
import uuid

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from langchain_core.messages import (
    AIMessage,
    HumanMessage,
    SystemMessage,
)

from assistant.api.dependencies import (
    get_session,
    require_bearer_token,
)
from assistant.models.conversation import Conversation
from assistant.models.message import Message
from assistant.services.assistant_profiles import get_assistant_prompt
from assistant.services.llm_gateway import LLMGatewayError
from assistant.api.routers.llm_graph import build_llm_graph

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
        # 1. Get existing conversation or create a new one.
        if data.conversation_id:
            conversation = await session.get(
                Conversation,
                data.conversation_id,
            )

            if conversation is None:
                raise HTTPException(
                    status_code=404,
                    detail="Conversation not found.",
                )
        else:
            conversation = Conversation(
                id=str(uuid.uuid4()),
                started_at=datetime.now(timezone.utc),
            )
            session.add(conversation)
            await session.flush()

        # 2. Retrieve previous conversation messages.
        result = await session.scalars(
            select(Message)
            .where(Message.conversation_id == conversation.id)
            .order_by(Message.id)
        )

        history = list(result)

        # 3. Build messages for the LLM.
        system_prompt = get_assistant_prompt(data.assistant_type)

        if data.system_prompt:
            system_prompt += "\n\nAdditional instructions:\n" + data.system_prompt

        messages = [SystemMessage(content=system_prompt)]

        for item in history:
            if item.role == "user":
                messages.append(HumanMessage(content=item.content))
            elif item.role == "assistant":
                messages.append(AIMessage(content=item.content))

        messages.append(HumanMessage(content=data.message))

        # 4. Build and execute the LangGraph workflow.
        graph = build_llm_graph(session)

        graph_result = await graph.ainvoke(
            {
                "messages": messages,
                "assistant_type": data.assistant_type,
                "conversation_id": conversation.id,
                "model_id": data.model_id,
                "response": "",
                "usage_records": [],
            }
        )

        # 5. Extract final response.
        response_text = graph_result["response"]

        # 6. Aggregate usage across all LLM calls in this graph run.
        usage_records = graph_result["usage_records"]

        if not usage_records:
            raise RuntimeError("The LLM workflow returned no usage records.")

        input_tokens = sum(item["input_tokens"] for item in usage_records)

        output_tokens = sum(item["output_tokens"] for item in usage_records)

        total_cost = sum(item["total_cost"] for item in usage_records)

        final_usage = usage_records[-1]

        # 7. Save the user message and final assistant response.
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

        # 8. Return the response.
        return LLMChatResponse(
            request_id=final_usage["request_id"],
            conversation_id=conversation.id,
            response=response_text,
            provider=final_usage["provider"],
            model_name=final_usage["model_name"],
            input_tokens=input_tokens,
            output_tokens=output_tokens,
            total_cost=total_cost,
        )

    except HTTPException:
        raise

    except LLMGatewayError as exc:
        await session.rollback()

        raise HTTPException(
            status_code=503,
            detail=str(exc),
        ) from exc

    except ValueError as exc:
        await session.rollback()

        raise HTTPException(
            status_code=400,
            detail=str(exc),
        ) from exc

    except Exception:
        await session.rollback()
        raise
