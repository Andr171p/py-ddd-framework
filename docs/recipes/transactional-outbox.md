# Сохранить изменение и поставить задачу в очередь

В `dio.media.srv/src/application/uploads/commands.py` при завершении загрузки команда передаёт сеанс и созданный медиаобъект в `save_events_to_outbox`, затем фиксирует изменения. Та же схема подходит для одного объекта. Ниже используем `Preview` из [примера доменного события](../concepts/events.md).

## Шаг 1. Записать данные и события

```python
from typing import Protocol
from uuid import UUID

from ddf.application.exceptions import NotFoundError
from ddf.application.outbox import OutboxStore, save_events_to_outbox
from ddf.application.repositories import LockableRepository, Repository
from ddf.application.uow import UnitOfWork


class PreviewRepository(Repository[Preview], LockableRepository[Preview], Protocol):
    pass


async def complete_preview(
    preview_id: UUID,
    *,
    previews: PreviewRepository,
    outbox: OutboxStore,
    uow: UnitOfWork,
) -> None:
    async with uow:
        preview = await previews.read_for_update(preview_id)
        if preview is None:
            raise NotFoundError("Превью не найдено")

        preview.complete()
        await previews.update(preview)
        await save_events_to_outbox(outbox, preview)
        await uow.commit()
```

Передайте репозиторию и `SqlAlchemyOutboxStore` одну и ту же сессию. Она же может служить `uow`. Если запись сообщения завершится ошибкой, выход из блока сессии закроет незавершённую транзакцию с откатом. Запрос к брокеру из этой функции не нужен.

## Шаг 2. Запустить отдельный процесс

До запуска импортируйте модуль с классом `PreviewReady`. Подготовьте функцию отправки типа `EventPublisher`. Для RabbitMQ это может быть `create_rabbit_publisher(broker, config, persist=True)` с подключённым брокером и настроенными очередями. Для внутренних событий предусмотрите свой обработчик. Стандартный отправитель RabbitMQ передаёт только публичные события.

```python
from contextlib import asynccontextmanager

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from ddf.application.events import EventPublisher
from ddf.application.outbox import OutboxConfig, OutboxProcessor
from ddf.infra.outbox.sqlalchemy import SqlAlchemyOutboxStore
from ddf.infra.outbox.worker import OutboxWorkerConfig, run_polling_worker


async def relay(
    sessions: async_sessionmaker[AsyncSession],
    publisher: EventPublisher,
) -> None:
    delivery = OutboxConfig()

    @asynccontextmanager
    async def processors():
        async with sessions() as session:
            yield OutboxProcessor(
                uow=session,
                outbox_store=SqlAlchemyOutboxStore(session),
                publisher=publisher,
                config=delivery,
            )

    await run_polling_worker(processors, OutboxWorkerConfig())
```

Обработчик получает свежую сессию для каждой порции сообщений. Не используйте эту сессию для параллельных операций внутри `publisher`.

Если важно уменьшить задержку после периода простоя, передайте `notify_channel="media_outbox"` в хранилище **на стороне команды**. Внутри `relay` замените вызов `run_polling_worker` следующим фрагментом. `engine` должен работать через `asyncpg` с той же базой данных.

```python
from ddf.infra.outbox.sqlalchemy import PostgresOutboxListener, run_postgres_notify_worker

listener = PostgresOutboxListener(engine, channel="media_outbox")
await run_postgres_notify_worker(processors, listener, OutboxWorkerConfig())
```

## Шаг 3. Проверить поведение при сбоях

1. Сымитируйте ошибку записи в outbox. В новой сессии убедитесь, что `ready` остался ложным.
2. Остановите обработчик и успешно завершите команду. В таблице должна остаться запись `pending`.
3. Запустите обработчик с недоступным брокером. После ошибки должны измениться `attempts` и `available_at`.
4. Повторно доставьте одно событие с тем же `event_id`. Получатель должен создать один результат.

Подробнее о [повторах, конкуренции и диагностике](../features/outbox.md).
