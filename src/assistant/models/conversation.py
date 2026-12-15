from datetime import datetime

from sqlalchemy import Boolean, DateTime, String
from sqlalchemy.orm import Mapped, mapped_column

from assistant.db.base import Base


class Conversation(Base):
    __tablename__ = "conversations"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    started_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )

    incognito: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    learning_paused: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False
    )
