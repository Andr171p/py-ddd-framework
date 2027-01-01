# Журнал доменных событий

Журнал помогает разобраться, какой запрос перевёл объект в новое состояние. Например, пользователь видит готовое превью, а получатель не получил уведомление. Сначала найдите событие готовности в журнале, затем проверьте состояние доставки того же `event_id` в [outbox](outbox.md), если приложение пишет оба вида записей.

## Записать событие

Подключите модель `EventOrm` к миграциям PostgreSQL. Таблица `stored_events` хранит время события `occurred_on` отдельно от времени записи `recorded_at`. В ней также есть `event_id`, `event_type`, `version`, `entity_id` и `entity_type`. Из контекста `correlation_id` попадает в отдельный столбец UUID, оставшиеся значения — в `meta`. В `payload` записываются только прикладные поля.

```python
from ddf.application.events import EventDispatcher, EventPublisher
from ddf.infra.events.sqlalchemy import SqlAlchemyEventStore
from sqlalchemy.ext.asyncio import AsyncSession


def make_dispatcher(session: AsyncSession, publisher: EventPublisher) -> EventDispatcher:
    return EventDispatcher(
        uow=session,
        evnt_publisher=publisher,
        event_store=SqlAlchemyEventStore(session),
    )
```

`EventDispatcher` вызывает `record_all`, передавая пары `(событие, сущность)`, затем фиксирует состояние вместе с журналом. Для полей JSONB проверьте поддержку типов значений вашим сериализатором SQLAlchemy. Журнал использует `get_event_payload`, который не переводит `UUID` и `datetime` в строки автоматически.

## Найти историю объекта

```python
from uuid import UUID
from ddf.application.dsl import Condition
from ddf.application.dtos import CursorPagination
from ddf.application.events import EventStore


async def history(store: EventStore, entity_id: UUID, cursor: str | None = None):
    return await store.find(
        CursorPagination(size=25, cursor=cursor),
        query=Condition(field="entityId", op="$eq", value=entity_id),
    )
```

При наличии следующей страницы верните `page.meta.next_cursor`. Для известного идентификатора события вызовите `await store.get(event_id)`. Результат — `StoredEvent` либо `None`.

Допустимые поля фильтра — `eventType`, `entityId`, `entityType`, `correlationId`, `occurredOn`, `recordedAt`, `version`. Для курсора используйте стандартную сортировку по `id`, в этой модели это псевдоним `event_id`. UUIDv7 не гарантирует порядок фиксации конкурирующих транзакций.

## Границы журнала

Журнал сохраняет только переданные события. Если запрос завершился с откатом, запись тоже исчезнет. Для аудита отклонённых действий понадобится отдельный путь записи. DDF не пересобирает сущность по истории событий и не выполняет фоновую доставку записей журнала.
