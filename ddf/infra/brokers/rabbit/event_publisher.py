from collections.abc import Sequence

from faststream.rabbit import ExchangeType, RabbitBroker, RabbitExchange

from ddf.application.events import EventPublisher, build_event_envelope, run_in_parallel, run_in_sequence
from ddf.domain.events import Event

from .config import RabbitConfig


def get_rabbit_routing_key(event: Event) -> str:
    """
    Определяет ключ маршрутизации на основе имени доменного события.

    Преобразует CamelCase имя класса в lowercase с разделением точками, убирая суффикс 'Event'.

    Формат преобразования: '<context>.<entity>.<fact>'
    """

    return f"{event.event_type}.v{event.version}"


def create_rabbit_publisher(
    broker: RabbitBroker,
    config: RabbitConfig,
    *,
    use_concurrent: bool = False,
    max_concurrent: int | None = None,
    persist: bool = False,
) -> EventPublisher:
    """
    Фабрика для сборки EventPublisher под RabbitMQ.

    Args:
        broker: Экземпляр RabbitBroker из FastStream для физической отправки сообщений.
        config: Объект конфигурации RabbitConfig, содержащий настройки exchange.
        use_concurrent: Флаг для переключения режима отправки. Если True — события
            публикуются параллельно через asyncio.gather, если False — строго последовательно.
        max_concurrent: Максимальное количество одновременно выполняемых сетевых запросов
            к брокеру в параллельном режиме (лимит асинхронного семафора). Используется
            только при use_concurrent=True.
        persist: Рекомендуется использовать ``True`` для Outbox и ``False`` для best-effort доставки.

    Returns:
        Callable (EventPublisher), готовую к интеграции в Application слой.
    """

    exchange = RabbitExchange(config.exchange, type=ExchangeType.TOPIC, durable=True)

    async def publish(event: Event) -> None:
        if not event.is_public:
            return

        envelope = build_event_envelope(event, producer=config.producer)
        await broker.publish(
            envelope.model_dump(mode="json"),
            exchange=exchange,
            routing_key=get_rabbit_routing_key(event),
            message_id=str(envelope.event_id),
            correlation_id=envelope.correlation_id,
            persist=persist,
        )

    async def rabbit_publisher(events: Sequence[Event]) -> None:
        if not events:
            return

        if use_concurrent:
            await run_in_parallel(events, publish, max_concurrent=max_concurrent)
        else:
            await run_in_sequence(events, publish)

    return rabbit_publisher
