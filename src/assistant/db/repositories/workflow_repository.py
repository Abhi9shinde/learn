from sqlalchemy.ext.asyncio import AsyncSession

from assistant.db.repositories.base_repository import BaseRepository
from assistant.models.workflow import Workflow


class WorkflowRepository(BaseRepository[Workflow]):
    def __init__(self, session: AsyncSession):
        super().__init__(session, Workflow)
