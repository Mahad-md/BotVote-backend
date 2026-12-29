from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from core.database import Base
from models.user import now


class Poll(Base):
    __tablename__ = "polls"

    id: Mapped[str] = mapped_column(String(60), primary_key=True)
    question: Mapped[str] = mapped_column(Text)
    category: Mapped[str] = mapped_column(String(20))
    kind: Mapped[str] = mapped_column(String(10))
    context: Mapped[str | None] = mapped_column(Text)
    author: Mapped[str] = mapped_column(String(20))
    author_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"), index=True)  # None: starter poll
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now, index=True)

    options: Mapped[list["Option"]] = relationship(order_by="Option.id", cascade="all, delete-orphan")
    bot_votes: Mapped[list["BotVote"]] = relationship(cascade="all, delete-orphan")


class Option(Base):
    __tablename__ = "options"

    poll_id: Mapped[str] = mapped_column(ForeignKey("polls.id", ondelete="CASCADE"), primary_key=True)
    id: Mapped[str] = mapped_column(String(4), primary_key=True)  # o0 to o3
    label: Mapped[str] = mapped_column(Text)
    description: Mapped[str | None] = mapped_column(Text)


class BotVote(Base):
    """One row per bot and poll, created with the poll. status: pending, done or failed."""

    __tablename__ = "bot_votes"

    poll_id: Mapped[str] = mapped_column(ForeignKey("polls.id", ondelete="CASCADE"), primary_key=True)
    bot: Mapped[str] = mapped_column(String(10), primary_key=True)
    status: Mapped[str] = mapped_column(String(10), default="pending", index=True)
    option_id: Mapped[str | None] = mapped_column(String(4))
    reason: Mapped[str | None] = mapped_column(Text)
    model: Mapped[str | None] = mapped_column(String(60))
    asked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # Times the model replied without a usable vote. Failed calls are not counted.
    bad_answers: Mapped[int] = mapped_column(default=0)
