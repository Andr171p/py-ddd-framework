from collections.abc import Sequence
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ddf.application.context import get_context
from ddf.application.dtos import CursorPagination, Page, QueryDTO, Sort
from ddf.application.events import CollectedEvent, StoredEvent, get_event_payload
from ddf.domain.events import Event
from ddf.domain.models import Entity
from ddf.infra.database.sqlalchemy.filters import compile_filter
from ddf.infra.database.sqlalchemy.utils import paginate

from .models import EventOrm

_FILTER_WHITELIST = frozenset(
    {
        "eventType",
        "entityId",
        "entityType",
        "correlationId",
        "occurredOn",
        "recordedAt",
        "version",
    }
)


def _build_event_orm(event: Event, entity: Entity) -> EventOrm:
    context = get_context()
    meta = {k: v for k, v in context.items() if k != "correlation_id"}
    return EventOrm(
        event_id=event.event_id,
        event_type=event.event_type,
        version=event.version,
        occurred_on=event.occurred_on,
        entity_id=entity.id,
        entity_type=type(entity).__name__,
        correlation_id=context.get("correlation_id"),
        meta=meta,
        payload=get_event_payload(event),
    )


class SqlAlchemyEventStore:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def record_all(self, events: Sequence[CollectedEvent]) -> None:
        models = [_build_event_orm(event, entity) for event, entity in events]
        self._session.add_all(models)
        await self._session.flush()

    async def get(self, event_id: UUID) -> StoredEvent | None:
        stmt = select(EventOrm).where(EventOrm.event_id == event_id)
        model = await self._session.scalar(stmt)
        return None if model is None else StoredEvent.model_validate(model)

    async def find(
        self,
        pagination: CursorPagination,
        query: QueryDTO | None = None,
        sort: Sort | None = None,
    ) -> Page[StoredEvent]:
        stmt = select(EventOrm)

        if query:
            stmt = stmt.where(compile_filter(EventOrm, query, _FILTER_WHITELIST))

        return await paginate(
            session=self._session,
            model=EventOrm,
            stmt=stmt,
            pagination=pagination,
            from_model=StoredEvent.model_validate,
            sort=sort,
        )
