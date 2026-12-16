from fastapi import APIRouter, Depends, status
from sqlalchemy.ext.asyncio import AsyncSession

from assistant.api.dependencies import get_session, require_bearer_token
from assistant.schemas.llm import (
    LLMModelCreate,
    LLMModelList,
    LLMModelResponse,
    LLMModelUpdate,
)
from assistant.services.llm_config_service import LLMConfigService

router = APIRouter(
    prefix="/llm/models",
    tags=["llm"],
    dependencies=[Depends(require_bearer_token)],
)


@router.get("", response_model=LLMModelList)
async def list_models(
    session: AsyncSession = Depends(get_session),
):
    models = await LLMConfigService(session).list_models()

    return {
        "models": models,
        "total": len(models),
    }


@router.post(
    "",
    response_model=LLMModelResponse,
    status_code=status.HTTP_201_CREATED,
)
async def create_model(
    data: LLMModelCreate,
    session: AsyncSession = Depends(get_session),
):
    return await LLMConfigService(session).create_model(data)


@router.patch("/{model_id}", response_model=LLMModelResponse)
async def update_model(
    model_id: int,
    data: LLMModelUpdate,
    session: AsyncSession = Depends(get_session),
):
    return await LLMConfigService(session).update_model(model_id, data)


@router.put("/{model_id}/default", response_model=LLMModelResponse)
async def set_default_model(
    model_id: int,
    session: AsyncSession = Depends(get_session),
):
    return await LLMConfigService(session).set_default(model_id)
