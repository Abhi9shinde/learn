import asyncio
import os
import re
import time
import uuid
from dataclasses import dataclass
from typing import Sequence

from langchain_core.messages import BaseMessage
from langchain_anthropic import ChatAnthropic
from langchain_openai import ChatOpenAI
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from assistant.models.llm_model import LLMModel
from assistant.models.llm_usage import LLMUsage


@dataclass
class GatewayResponse:
    content: str | list
    request_id: str
    provider: str
    model_name: str
    input_tokens: int
    output_tokens: int
    total_cost: float
    message: BaseMessage


class LLMGatewayError(Exception):
    pass


class LLMGateway:
    def __init__(self, session: AsyncSession):
        self.session = session

    async def invoke(
        self,
        messages: Sequence[BaseMessage],
        *,
        assistant_type: str = "general",
        conversation_id: str | None = None,
        model_id: int | None = None,
        tools: list | None = None,
    ) -> GatewayResponse:

        request_id = str(uuid.uuid4())
        models = await self._get_models(model_id)

        if not models:
            raise LLMGatewayError("No enabled LLM models are configured.")

        attempts = []

        for model in models:
            for attempt in range(1, model.max_retries + 2):
                start_time = time.monotonic()

                try:
                    client = self._create_client(model)

                    if tools:
                        client = client.bind_tools(tools)

                    response = await asyncio.wait_for(
                        client.ainvoke(messages),
                        timeout=model.timeout_seconds,
                    )

                    input_tokens, output_tokens = self._get_token_usage(response)

                    input_cost = (
                        input_tokens * model.input_price_per_million
                    ) / 1_000_000

                    output_cost = (
                        output_tokens * model.output_price_per_million
                    ) / 1_000_000

                    total_cost = input_cost + output_cost

                    duration_ms = int((time.monotonic() - start_time) * 1000)

                    await self._record_usage(
                        request_id=request_id,
                        conversation_id=conversation_id,
                        assistant_type=assistant_type,
                        model=model,
                        attempt_number=attempt,
                        success=True,
                        input_tokens=input_tokens,
                        output_tokens=output_tokens,
                        input_cost=input_cost,
                        output_cost=output_cost,
                        total_cost=total_cost,
                        duration_ms=duration_ms,
                    )

                    return GatewayResponse(
                        content=response.content,
                        request_id=request_id,
                        provider=model.provider,
                        model_name=model.model_name,
                        input_tokens=input_tokens,
                        output_tokens=output_tokens,
                        total_cost=total_cost,
                        message=response,
                    )

                except Exception as exc:
                    duration_ms = int((time.monotonic() - start_time) * 1000)

                    safe_error = self._safe_error(str(exc))
                    attempts.append(
                        f"{model.provider}/{model.model_name} "
                        f"attempt {attempt}: {safe_error}"
                    )

                    await self._record_usage(
                        request_id=request_id,
                        conversation_id=conversation_id,
                        assistant_type=assistant_type,
                        model=model,
                        attempt_number=attempt,
                        success=False,
                        input_tokens=0,
                        output_tokens=0,
                        input_cost=0.0,
                        output_cost=0.0,
                        total_cost=0.0,
                        duration_ms=duration_ms,
                        error=safe_error,
                    )

                    if not self._should_retry(exc, model):
                        break

                    if attempt <= model.max_retries:
                        await asyncio.sleep(model.retry_delay_seconds)

        details = "; ".join(attempts)

        raise LLMGatewayError(
            f"All configured LLM attempts failed. Attempts: {details}"
        )

    async def _get_models(
        self,
        model_id: int | None,
    ) -> list[LLMModel]:

        if model_id is not None:
            selected = await self.session.get(LLMModel, model_id)

            if selected is None or not selected.enabled:
                raise LLMGatewayError("Requested model does not exist or is disabled.")

            result = await self.session.scalars(
                select(LLMModel)
                .where(
                    LLMModel.enabled.is_(True),
                    LLMModel.id != selected.id,
                )
                .order_by(
                    LLMModel.fallback_priority,
                    LLMModel.id,
                )
            )

            return [selected, *list(result)]

        result = await self.session.scalars(
            select(LLMModel)
            .where(LLMModel.enabled.is_(True))
            .order_by(
                LLMModel.is_default.desc(),
                LLMModel.fallback_priority,
                LLMModel.id,
            )
        )

        return list(result)

    def _create_client(self, model: LLMModel):

        provider = model.provider.lower()

        if provider == "anthropic":
            api_key = os.getenv("ANTHROPIC_API_KEY")

            if not api_key:
                raise RuntimeError("ANTHROPIC_API_KEY is not configured.")

            return ChatAnthropic(
                model=model.model_name,
                api_key=api_key,
                timeout=model.timeout_seconds,
                max_retries=0,
            )

        if provider == "openai":
            api_key = os.getenv("OPENAI_API_KEY")

            if not api_key:
                raise RuntimeError("OPENAI_API_KEY is not configured.")

            return ChatOpenAI(
                model=model.model_name,
                api_key=api_key,
                timeout=model.timeout_seconds,
                max_retries=0,
            )

        raise ValueError(f"Unsupported LLM provider: {provider}")

    @staticmethod
    def _get_token_usage(response: BaseMessage) -> tuple[int, int]:

        usage = getattr(response, "usage_metadata", None)

        if usage:
            return (
                int(usage.get("input_tokens", 0)),
                int(usage.get("output_tokens", 0)),
            )

        metadata = getattr(response, "response_metadata", {}) or {}
        usage = metadata.get("usage", {}) or {}

        return (
            int(
                usage.get(
                    "input_tokens",
                    usage.get("prompt_tokens", 0),
                )
            ),
            int(
                usage.get(
                    "output_tokens",
                    usage.get("completion_tokens", 0),
                )
            ),
        )

    @staticmethod
    def _should_retry(
        exc: Exception,
        model: LLMModel,
    ) -> bool:

        error = str(exc).lower()

        retry_conditions = {
            "timeout": (
                isinstance(exc, (TimeoutError, asyncio.TimeoutError))
                or "timeout" in error
            ),
            "rate_limit": (
                "429" in error or "rate limit" in error or "too many requests" in error
            ),
            "server_error": (
                any(code in error for code in ["500", "502", "503", "504"])
                or "internal server error" in error
            ),
            "connection": ("connection" in error or "network" in error),
        }

        configured = model.retry_on or []

        return any(retry_conditions.get(condition, False) for condition in configured)

    async def _record_usage(
        self,
        *,
        request_id: str,
        conversation_id: str | None,
        assistant_type: str,
        model: LLMModel,
        attempt_number: int,
        success: bool,
        input_tokens: int,
        output_tokens: int,
        input_cost: float,
        output_cost: float,
        total_cost: float,
        duration_ms: int,
        error: str | None = None,
    ) -> None:

        self.session.add(
            LLMUsage(
                request_id=request_id,
                conversation_id=conversation_id,
                assistant_type=assistant_type,
                provider=model.provider,
                model_name=model.model_name,
                attempt_number=attempt_number,
                success=success,
                input_tokens=input_tokens,
                output_tokens=output_tokens,
                input_cost=input_cost,
                output_cost=output_cost,
                total_cost=total_cost,
                duration_ms=duration_ms,
                error=error,
            )
        )

        await self.session.commit()

    @staticmethod
    def _safe_error(error: str) -> str:

        for key in [
            "ANTHROPIC_API_KEY",
            "OPENAI_API_KEY",
            "GOOGLE_API_KEY",
        ]:
            value = os.getenv(key)

            if value:
                error = error.replace(value, "[REDACTED]")

        error = re.sub(
            r"(sk-[A-Za-z0-9_-]{10,})",
            "[REDACTED]",
            error,
        )

        return error
