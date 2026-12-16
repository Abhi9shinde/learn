from datetime import datetime
from typing import Any

from pydantic import Field, model_validator

from assistant.schemas.common import APIModel


class LLMModelCreate(APIModel):
    provider: str = Field(min_length=1, max_length=50)
    model_name: str = Field(min_length=1, max_length=150)

    enabled: bool = True
    is_default: bool = False

    input_price_per_million: float = Field(default=0.0, ge=0)
    output_price_per_million: float = Field(default=0.0, ge=0)

    timeout_seconds: int = Field(default=30, gt=0)
    max_retries: int = Field(default=2, ge=0)
    retry_delay_seconds: float = Field(default=1.0, ge=0)

    fallback_priority: int = Field(default=100, ge=0)
    retry_on: list[str] = Field(default_factory=list)

    @model_validator(mode="after")
    def normalize_names(self):
        self.provider = self.provider.strip().lower()
        self.model_name = self.model_name.strip()

        if not self.provider or not self.model_name:
            raise ValueError("Provider and model name cannot be empty.")

        return self


class LLMModelUpdate(APIModel):
    enabled: bool | None = None
    is_default: bool | None = None

    input_price_per_million: float | None = Field(default=None, ge=0)
    output_price_per_million: float | None = Field(default=None, ge=0)

    timeout_seconds: int | None = Field(default=None, gt=0)
    max_retries: int | None = Field(default=None, ge=0)
    retry_delay_seconds: float | None = Field(default=None, ge=0)

    fallback_priority: int | None = Field(default=None, ge=0)
    retry_on: list[str] | None = None


class LLMModelResponse(APIModel):
    id: int
    provider: str
    model_name: str
    enabled: bool
    is_default: bool

    input_price_per_million: float
    output_price_per_million: float

    timeout_seconds: int
    max_retries: int
    retry_delay_seconds: float

    fallback_priority: int
    retry_on: list[str]

    created_at: datetime
    updated_at: datetime


class LLMModelList(APIModel):
    models: list[LLMModelResponse]
    total: int
