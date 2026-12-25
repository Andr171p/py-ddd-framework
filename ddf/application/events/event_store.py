from typing import Protocol

from collections.abc import Mapping, Sequence
from uuid import UUID

from pydantic import AwareDatetime, BaseModel, ConfigDict, PositiveInt
from pydantic.alias_generators import to_camel

from ddf.application.dtos import CursorPagination, Page, QueryDTO, Sort

from .types import CollectedEvent


class StoredEvent(BaseModel):
    """Read Model для чтения сохранённых событий."""

    model_config = ConfigDict(
        frozen=True,
        extra="forbid",
        from_attributes=True,
        populate_by_name=True,
        alias_generator=to_camel,
    )

    event_id: UUID
    event_type: str
    version: PositiveInt

    occurred_on: AwareDatetime
    recorded_at: AwareDatetime

    entity_id: UUID | None = None
    entity_type: str | None = None
    correlation_id: UUID | None = None

    meta: Mapping[str, object] | None = None
    payload: Mapping[str, object]


class EventStore(Protocol):
    async def record_all(self, events: Sequence[CollectedEvent]) -> None: ...

    async def get(self, event_id: UUID) -> StoredEvent | None: ...

    async def find(
        self,
        pagination: CursorPagination,
        query: QueryDTO | None = None,
        sort: Sort | None = None,
    ) -> Page[StoredEvent]: ...
