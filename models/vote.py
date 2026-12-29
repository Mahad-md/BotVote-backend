from datetime import datetime

from sqlalchemy import DateTime, ForeignKeyConstraint, Index, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from core.database import Base
from models.user import now


class Vote(Base):
    """A human vote. The database itself refuses a second one per browser or device."""

    __tablename__ = "votes"
    __table_args__ = (
        ForeignKeyConstraint(["poll_id", "option_id"], ["options.poll_id", "options.id"], ondelete="CASCADE"),
        UniqueConstraint("poll_id", "device_key"),
        Index("ix_votes_poll_network", "poll_id", "network_key"),
    )

    poll_id: Mapped[str] = mapped_column(String(60), primary_key=True)
    voter_key: Mapped[str] = mapped_column(String(64), primary_key=True)
    device_key: Mapped[str] = mapped_column(String(64))
    network_key: Mapped[str] = mapped_column(String(64))
    option_id: Mapped[str] = mapped_column(String(4))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
