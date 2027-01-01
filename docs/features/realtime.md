# WebSocket и доставка событий

В чате один участник пишет с телефона, а другой ждёт сообщение в браузере. Запрос отправителя может попасть на любой процесс API. Открытый WebSocket получателя при этом принадлежит ровно одному процессу. Для рассылки по всем репликам нужен общий канал, а внутри каждого процесса — локальный список соединений.

```mermaid
flowchart LR
    W[Запись сообщения] --> DB[(База и outbox)]
    DB --> P[Публикатор]
    P --> B[Redis или RabbitMQ]
    B --> A[Менеджер соединений A]
    B --> C[Менеджер соединений B]
    A --> Q[Очередь телефона]
    C --> R[Очередь браузера]
```

`ConnectionManager` хранит открытые соединения и их членство в комнатах в памяти процесса. `Room` — внутренний адрес рассылки, например `chat:acme:42`. Клиент запрашивает подписку на ресурс через `Subscription`, а приложение проверяет право и само вычисляет адрес комнаты.

## Допуск соединения

В DIOS Messenger API выдаёт короткоживущий билет для подключения. По билету сервер получает сведения о пользователе. Выдача и проверка билетов относятся к приложению. Если билет одноразовый, его проверку и удаление стоит объединить в одну операцию, например через `RedisCache.pop` для записи в подходящем формате. Две отдельные команды чтения и удаления оставляют окно для одновременных запросов.

DDF получает проверенный идентификатор через зависимость FastAPI. `create_ws_admitter` ограничивает частоту попыток и количество открытых соединений. По умолчанию одному субъекту разрешено 10 попыток за минуту и до 5 одновременных соединений. Один и тот же идентификатор должен использоваться на всех репликах. Если квота действует отдельно в каждой организации, включите в него идентификатор организации.

## Сборка приложения

Пример адаптирует схему `tests/apps/realtime_tickets` к чату. Функция `consume_ticket` принимает предъявленный билет, возвращает объект с полями `user_id` и `organization_id` либо `None`. Функция `can_read` проверяет доступ для каждой новой подписки и получает объект пользователя и UUID чата. Обе зависимости асинхронные.

```python
from contextlib import asynccontextmanager
from uuid import UUID

from fastapi import Depends, FastAPI, WebSocket, WebSocketException
from redis.asyncio import Redis

from ddf.api.ws import (
    WsAdmission, WsConfig, WsContainer, create_ws_admitter,
    handle_subscription_commands, serve_websocket,
)
from ddf.application.realtime import ConnectionManager, Room, Subscription
from ddf.application.realtime.exceptions import SubscriptionDeniedError
from ddf.infra.limits.concurrency.redis import RedisConcurrencyLimiter
from ddf.ratelimit.redis import RedisRateLimiter


def chat_app(redis_url: str, consume_ticket, can_read) -> FastAPI:
    manager = ConnectionManager(max_subscriptions=64)

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        async with Redis.from_url(redis_url) as redis:
            ws = WsContainer(
                config=WsConfig(),
                connection_manager=manager,
                rate_limiter=RedisRateLimiter(redis, prefix="chat:rl"),
                concurrency_limiter=RedisConcurrencyLimiter(redis, prefix="chat:active"),
            )
            try:
                yield {"ws": ws}
            finally:
                manager.shutdown()

    app = FastAPI(lifespan=lifespan)

    async def subject(websocket: WebSocket, ticket: str) -> str:
        actor = await consume_ticket(ticket)
        if actor is None:
            raise WebSocketException(code=1008)
        websocket.state.actor = actor
        return f"{actor.organization_id}:{actor.user_id}"

    admit = create_ws_admitter(subject)

    @app.websocket("/ws")
    async def chat(websocket: WebSocket, admission: WsAdmission = Depends(admit)):
        actor = websocket.state.actor

        async def resolve(sub: Subscription) -> Room:
            if sub.topic != "chat":
                raise SubscriptionDeniedError()
            try:
                chat_id = UUID(sub.key)
            except ValueError as exc:
                raise SubscriptionDeniedError() from exc
            if not await can_read(actor, chat_id):
                raise SubscriptionDeniedError()
            return Room(f"chat:{actor.organization_id}:{chat_id}")

        await serve_websocket(
            websocket,
            lambda conn: handle_subscription_commands(conn, resolve_room=resolve),
            admission=admission,
        )

    return app
```

Контейнер нужен в `websocket.state["ws"]`. Здесь его передаёт сервер ASGI через состояние `lifespan`. В Messenger промежуточный обработчик ASGI кладёт его в `scope["state"]["ws"]`. Записи только в `app.state` недостаточно. В примере Redis обслуживает ограничения доступа, а рассылка пока локальная. Межпроцессную доставку подключим ниже.

`serve_websocket` принимает соединение, регистрирует его на время работы, параллельно читает команды и отправляет накопившиеся сообщения. Зависимость допуска продлевает аренду места каждые треть срока и освобождает его при выходе. При потере аренды соединение закрывается с кодом 1013. Для служебной комнаты пользователя передайте в `initial_rooms` адреса, уже проверенные сервером. Клиентская отписка не снимает такое закрепление.

## Протокол клиента

Отправьте текстовый JSON с собственным идентификатором команды.

```json
{
  "id": "ef8cbd7d-fced-4453-ac17-409314c383db",
  "type": "subscription.subscribe",
  "payload": {"topic": "chat", "key": "4b2471bc-9d82-469e-9606-ec148f1c673f"}
}
```

Ответ `subscription.subscribed` содержит `replyTo` с идентификатором команды. Для отписки отправьте `subscription.unsubscribe` с новым `id` и прежним `payload`. Клиент получает `subscription.unsubscribed`. При отказе проверяйте `payload.code` ответа `error`.

| Код | Что проверить |
|---|---|
| `forbidden` | Право доступа к запрошенному ресурсу и формат его идентификатора |
| `authorization_timeout` | Длительность проверки доступа. По умолчанию на неё отведено 5 секунд |
| `subscription_limit` | Число подписок соединения. По умолчанию до 64 |
| `invalid_command` | Формат и тип команды. Пять последовательных ошибок по умолчанию приводят к закрытию с кодом 1008 |

Настройки `WsConfig` можно менять через окружение, например `WS_ADMISSION__MAX_CONCURRENT_CONNECTIONS=3`. Встроенный обработчик проверяет размер текстового сообщения (по умолчанию 16 КиБ) и число ошибочных команд подряд. Поле `subscription.command_rate_policy` само по себе не включает ограничение частоты команд. Если это необходимо, добавьте проверку в собственный цикл чтения и вызывайте `dispatch_subscription_command` из `ddf.api.ws.commands` после разбора разрешённой команды.

!!! warning "Отзыв доступа"
    Проверка при подписке не отзывает существующее членство в комнате. Если участника исключили из чата, передайте изменение всем репликам и удалите подписку или закройте соответствующие соединения. При повторном подключении проверьте доступ заново.

## Рассылка между репликами

Установите дополнение `redis` или `rabbit` для нужного адаптера FastStream. В каждом процессе до запуска брокера зарегистрируйте обработчик на том же `manager`, который используется в `WsContainer`.

=== "Redis"

    ```python
    from faststream.redis import RedisBroker
    from ddf.infra.realtime.redis import (
        create_redis_realtime_publisher,
        register_redis_realtime_consumer,
    )


    def redis_delivery(url, manager):
        broker = RedisBroker(url)
        channel = "chat.realtime"
        register_redis_realtime_consumer(broker, manager, channel=channel)
        return broker, create_redis_realtime_publisher(broker, channel=channel)
    ```

    Подходит, когда Redis уже используется для лимитов. Активные подписчики получают события канала. Во время разрыва связи события не накапливаются.

=== "RabbitMQ"

    ```python
    from faststream.rabbit import ExchangeType, RabbitBroker, RabbitExchange
    from ddf.infra.realtime.rabbit import (
        create_rabbit_realtime_publisher,
        register_rabbit_realtime_consumer,
    )


    def rabbit_delivery(url, manager):
        broker = RabbitBroker(url)
        exchange = RabbitExchange("chat.realtime", type=ExchangeType.FANOUT, durable=False)
        register_rabbit_realtime_consumer(broker, manager, exchange=exchange)
        return broker, create_rabbit_realtime_publisher(broker, exchange=exchange)
    ```

    Обменник типа `FANOUT` передаёт копию каждой реплике. Адаптер создаёт для неё отдельную временную очередь. Общая очередь с конкурирующими получателями доставила бы событие только одному процессу.

В `lifespan` получите `broker, publish` из выбранной функции, вызовите `await broker.start()` до приёма соединений и `await broker.close()` при завершении. Передайте `publish` обработчику исходящих событий. Вот пример уведомления об изменении истории чата.

```python
from datetime import datetime
from uuid import UUID
from ddf.application.realtime import Event, Room


async def notify(publish, org_id: UUID, chat_id: UUID, event_id: UUID,
                 occurred_at: datetime, seq: int) -> None:
    event = Event(
        id=event_id, occurred_at=occurred_at,
        type="chat.changed", payload={"seq": seq},
    )
    await publish(event, to=Room(f"chat:{org_id}:{chat_id}"))
```

Локальный обработчик брокера сам вызовет `manager.emit(event, to=room)`. Дополнительный прямой вызов в том же процессе может дать клиенту дубликат.

## Медленный клиент и восстановление

`ConnectionManager.emit` сериализует событие один раз и помещает его в очереди подключений комнаты. По умолчанию предел события составляет 64 КиБ, а очередь каждого соединения вмещает 128 сообщений. Увеличение очереди допускает более длинные всплески, но увеличивает память и задержку отстающего клиента.

* `OverflowPolicy.DISCONNECT` закрывает переполненное соединение с кодом 1013. Подходит для последовательной истории с возможностью дочитать пропущенное.
* `DROP_OLDEST` удаляет самый старый элемент. Полезно для обновляемых показателей. Очередь общая для всего соединения, поэтому можно потерять и ответ на команду.
* `BLOCK` требует явного `await connection.put(...)`. Стандартные `emit` и `send_reply` используют синхронный `offer` и с этой политикой несовместимы.

Сохраните важное изменение вместе с [исходящим событием](outbox.md). После переподключения запросите историю после последнего применённого номера и удалите дубликаты. В DIOS Messenger метод `get_events` проверяет, осталась ли требуемая часть журнала. Если она уже очищена, клиенту нужен свежий снимок. Так отказ брокера или переполнение очереди не вынуждают считать уведомления единственным источником данных.
