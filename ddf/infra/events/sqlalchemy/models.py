from typing import Any

from datetime import datetime

from sqlalchemy import DateTime, Index, func, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, synonym

from ddf.infra.database.sqlalchemy import Base
from ddf.infra.database.sqlalchemy.types import DatatimeTz, StrNull, UuidNull, UuidPk


class EventOrm(Base):
    __tablename__ = "stored_events"

    id = synonym("event_id")

    event_id: Mapped[UuidPk]
    event_type: Mapped[str]
    version: Mapped[int]
    occurred_on: Mapped[DatatimeTz]
    recorded_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )

    entity_id: Mapped[UuidNull]
    entity_type: Mapped[StrNull]

    meta: Mapped[dict[str, Any] | None] = mapped_column(JSONB, nullable=True)

    correlation_id: Mapped[UuidNull]
    payload: Mapped[dict[str, Any]] = mapped_column(JSONB)

    __table_args__ = (
        Index("ix_stored_events_entity", "entity_type", "entity_id", "event_id"),
        Index(
            "ix_stored_events_correlation",
            "correlation_id",
            "event_id",
            postgresql_where=text("correlation_id IS NOT NULL"),
        ),
        Index(
            "ix_stored_events_entity_id",
            "entity_id",
            "event_id",
            postgresql_where=text("entity_id IS NOT NULL"),
        ),
        Index("ix_stored_events_event_type", "event_type", "event_id"),
        Index("ix_stored_events_recorded_at", "recorded_at", "event_id"),
    )
