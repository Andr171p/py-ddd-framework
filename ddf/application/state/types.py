from dataclasses import dataclass
from datetime import datetime
from uuid import UUID


@dataclass(frozen=True, slots=True)
class State[T]:
    """Снимок значения с уникальной ревизией. ``expires_at=None`` означает бессрочное хранение."""

    value: T
    revision: UUID
    expires_at: datetime | None = None
