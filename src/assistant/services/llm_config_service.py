from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from assistant.models.llm_model import LLMModel
from assistant.schemas.llm import LLMModelCreate, LLMModelUpdate
from assistant.services.exceptions import ConflictError, NotFoundError, ValidationError


class LLMConfigService:
    def __init__(self, session: AsyncSession):
        self.session = session

    async def list_models(self) -> list[LLMModel]:
        result = await self.session.scalars(
            select(LLMModel).order_by(
                LLMModel.provider,
                LLMModel.model_name,
            )
        )
        return list(result.all())

    async def get_model(self, model_id: int) -> LLMModel:
        model = await self.session.get(LLMModel, model_id)

        if model is None:
            raise NotFoundError(f"LLM model {model_id} was not found.")

        return model

    async def create_model(self, data: LLMModelCreate) -> LLMModel:
        existing = await self.session.scalar(
            select(LLMModel).where(
                LLMModel.provider == data.provider,
                LLMModel.model_name == data.model_name,
            )
        )

        if existing is not None:
            raise ConflictError("This provider/model combination already exists.")

        if data.is_default and not data.enabled:
            raise ValidationError("A disabled model cannot be the default model.")

        if data.is_default:
            await self._clear_default()

        model = LLMModel(**data.model_dump())
        self.session.add(model)

        await self.session.commit()
        await self.session.refresh(model)

        return model

    async def update_model(
        self,
        model_id: int,
        data: LLMModelUpdate,
    ) -> LLMModel:
        model = await self.get_model(model_id)
        changes = data.model_dump(exclude_unset=True)

        if changes.get("enabled") is False and model.is_default:
            raise ValidationError(
                "Set another default model before disabling this model."
            )

        if changes.get("is_default") is True:
            if changes.get("enabled") is False or not model.enabled:
                raise ValidationError("A disabled model cannot be the default.")

            await self._clear_default()

        if changes.get("is_default") is False and model.is_default:
            raise ValidationError(
                "Choose another default model before removing the current default."
            )

        for field, value in changes.items():
            setattr(model, field, value)

        await self.session.commit()
        await self.session.refresh(model)

        return model

    async def set_default(self, model_id: int) -> LLMModel:
        model = await self.get_model(model_id)

        if not model.enabled:
            raise ValidationError("A disabled model cannot be the default.")

        await self._clear_default()
        model.is_default = True

        await self.session.commit()
        await self.session.refresh(model)

        return model

    async def _clear_default(self) -> None:
        result = await self.session.scalars(
            select(LLMModel).where(LLMModel.is_default.is_(True))
        )

        for model in result.all():
            model.is_default = False
