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
    content: object
    request_id: str
    provider: str
    model_name: str
    input_tokens: int
    output_tokens: int
    total_cost: float


class LLMGatewayError(Exception):
    """Raised when no configured model can complete an LLM request."""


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
    ) -> GatewayResponse:

        request_id = str(uuid.uuid4())

        models = await self._get_models(model_id)

        if not models:
            raise LLMGatewayError("No enabled LLM model is configured.")

        errors = []

        for model in models:
            for attempt in range(1, model.max_retries + 2):
                started = time.monotonic()

                try:
                    client = self._create_client(model)

                    response = await asyncio.wait_for(
                        client.ainvoke(messages),
                        timeout=model.timeout_seconds,
                    )

                    input_tokens, output_tokens = self._get_token_usage(response)

                    input_cost = (
                        input_tokens * model.input_price_per_million / 1_000_000
                    )

                    output_cost = (
                        output_tokens * model.output_price_per_million / 1_000_000
                    )

                    total_cost = input_cost + output_cost

                    await self._record_usage(
                        request_id=request_id,
                        conversation_id=conversation_id,
                        assistant_type=assistant_type,
                        model=model,
                        attempt=attempt,
                        success=True,
                        input_tokens=input_tokens,
                        output_tokens=output_tokens,
                        input_cost=input_cost,
                        output_cost=output_cost,
                        duration_ms=int((time.monotonic() - started) * 1000),
                    )

                    return GatewayResponse(
                        content=response.content,
                        request_id=request_id,
                        provider=model.provider,
                        model_name=model.model_name,
                        input_tokens=input_tokens,
                        output_tokens=output_tokens,
                        total_cost=total_cost,
                    )

                except Exception as exc:
                    duration_ms = int((time.monotonic() - started) * 1000)

                    error_message = self._safe_error(exc)

                    await self._record_usage(
                        request_id=request_id,
                        conversation_id=conversation_id,
                        assistant_type=assistant_type,
                        model=model,
                        attempt=attempt,
                        success=False,
                        duration_ms=duration_ms,
                        error=error_message,
                    )

                    errors.append(
                        f"{model.provider}/{model.model_name}, "
                        f"attempt {attempt}: {error_message}"
                    )

                    if not self._should_retry(exc, model):
                        break

                    if attempt <= model.max_retries:
                        await asyncio.sleep(model.retry_delay_seconds)

        raise LLMGatewayError(
            "All configured LLM attempts failed. " + " | ".join(errors)
        )

    async def _get_models(
        self,
        model_id: int | None,
    ) -> list[LLMModel]:

        if model_id is not None:
            selected = await self.session.get(LLMModel, model_id)

            if selected is None:
                raise LLMGatewayError(f"LLM model {model_id} does not exist.")

            if not selected.enabled:
                raise LLMGatewayError(f"LLM model {model_id} is disabled.")

            fallbacks = await self.session.scalars(
                select(LLMModel)
                .where(
                    LLMModel.enabled.is_(True),
                    LLMModel.id != selected.id,
                )
                .order_by(LLMModel.fallback_priority)
            )

            return [selected, *fallbacks.all()]

        default_model = await self.session.scalar(
            select(LLMModel).where(
                LLMModel.is_default.is_(True),
                LLMModel.enabled.is_(True),
            )
        )

        if default_model is None:
            raise LLMGatewayError("No enabled default LLM model is configured.")

        fallbacks = await self.session.scalars(
            select(LLMModel)
            .where(
                LLMModel.enabled.is_(True),
                LLMModel.id != default_model.id,
            )
            .order_by(LLMModel.fallback_priority)
        )

        return [default_model, *fallbacks.all()]

    def _create_client(self, model: LLMModel):
        provider = model.provider.lower()

        if provider == "anthropic":
            api_key = os.getenv("ANTHROPIC_API_KEY")

            if not api_key:
                raise LLMGatewayError("ANTHROPIC_API_KEY is not configured.")

            return ChatAnthropic(
                model=model.model_name,
                api_key=api_key,
                timeout=model.timeout_seconds,
                max_retries=0,
            )

        if provider == "openai":
            api_key = os.getenv("OPENAI_API_KEY")

            if not api_key:
                raise LLMGatewayError("OPENAI_API_KEY is not configured.")

            return ChatOpenAI(
                model=model.model_name,
                api_key=api_key,
                timeout=model.timeout_seconds,
                max_retries=0,
            )

        raise LLMGatewayError(f"Unsupported LLM provider: {provider}")

    @staticmethod
    def _get_token_usage(response) -> tuple[int, int]:
        usage = getattr(response, "usage_metadata", None) or {}

        input_tokens = usage.get("input_tokens", 0)
        output_tokens = usage.get("output_tokens", 0)

        if not input_tokens and not output_tokens:
            metadata = getattr(response, "response_metadata", {}) or {}
            provider_usage = metadata.get("usage", {}) or {}

            input_tokens = provider_usage.get(
                "input_tokens",
                provider_usage.get("prompt_tokens", 0),
            )
            output_tokens = provider_usage.get(
                "output_tokens",
                provider_usage.get("completion_tokens", 0),
            )

        return int(input_tokens or 0), int(output_tokens or 0)

    @staticmethod
    def _should_retry(exc: Exception, model: LLMModel) -> bool:
        if isinstance(exc, LLMGatewayError):
            return False

        if isinstance(exc, (TimeoutError, asyncio.TimeoutError)):
            return True

        message = str(exc).lower()

        categories = {
            "timeout": ("timeout", "timed out"),
            "rate_limit": ("rate limit", "rate_limit", "429"),
            "server_error": ("500", "502", "503", "504", "server error"),
            "connection": ("connection", "connect error"),
        }

        configured = model.retry_on or list(categories)

        return any(
            phrase in message
            for category in configured
            for phrase in categories.get(category, (category,))
        )

    @staticmethod
    def _safe_error(exc: Exception) -> str:
        message = str(exc)

        for key_name in ("ANTHROPIC_API_KEY", "OPENAI_API_KEY"):
            secret = os.getenv(key_name)
            if secret:
                message = message.replace(secret, "[REDACTED]")

        message = re.sub(
            r"(sk-[A-Za-z0-9_-]{8,})",
            "[REDACTED]",
            message,
        )

        return f"{type(exc).__name__}: {message[:1000]}"

    async def _record_usage(
        self,
        *,
        request_id: str,
        conversation_id: str | None,
        assistant_type: str,
        model: LLMModel,
        attempt: int,
        success: bool,
        input_tokens: int = 0,
        output_tokens: int = 0,
        input_cost: float = 0.0,
        output_cost: float = 0.0,
        duration_ms: int = 0,
        error: str | None = None,
    ) -> None:

        record = LLMUsage(
            request_id=request_id,
            conversation_id=conversation_id,
            assistant_type=assistant_type,
            provider=model.provider,
            model_name=model.model_name,
            attempt_number=attempt,
            success=success,
            input_tokens=input_tokens,
            output_tokens=output_tokens,
            input_cost=input_cost,
            output_cost=output_cost,
            total_cost=input_cost + output_cost,
            duration_ms=duration_ms,
            error=error,
        )

        self.session.add(record)

        # Persist each attempt, including failed attempts, immediately.
        await self.session.commit()
