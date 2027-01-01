# Журналы, трассировка и метрики

У пользователя загрузка завершилась, но обработка не началась. Сначала найдите запрос по `X-Request-ID`. Затем по [идентификатору операции](../concepts/context.md) проверьте запись outbox. Если задержки есть и у других заданий, сравните возраст сообщений и число ошибок отправки.

## Подключить к FastAPI

```python
from contextlib import asynccontextmanager

from fastapi import FastAPI

from ddf.api.logging import LoggingConfig, RequestLoggingMiddleware, configure_logging
from ddf.api.observability import ObservabilityConfig, configure_observability, instrument_fastapi

configure_logging(LoggingConfig())
runtime = configure_observability(ObservabilityConfig())


@asynccontextmanager
async def lifespan(app: FastAPI):
    try:
        yield
    finally:
        if runtime is not None:
            runtime.shutdown()


app = FastAPI(lifespan=lifespan)
app.add_middleware(RequestLoggingMiddleware)
instrument_fastapi(app, runtime=runtime)
```

=== "Локальная разработка"

    По умолчанию `LOG_LEVEL=INFO`, `LOG_FORMAT=console`, `OBSERVABILITY_ENABLED=false`. Работает журнал запросов. При отключённой телеметрии `configure_observability` возвращает `None`. Без настроенного SDK показатели не экспортируются.

=== "Развёртывание с коллектором"

    Подключите [дополнение](../getting-started/installation.md) `observability` и укажите адрес доступного из приложения коллектора OTLP по HTTP.

    ```text
    LOG_FORMAT=json
    OBSERVABILITY_ENABLED=true
    OTEL_SERVICE_NAME=media-api
    OTEL_EXPORTER_OTLP_ENDPOINT=http://otel-collector:4318
    ```

    Вызывайте `configure_observability` один раз на процесс. Функция устанавливает глобальные поставщики метрик и трассировок. Повторная настройка или конфликт с уже подключённым SDK приводит к ошибке. `OTEL_SDK_DISABLED=true` отключает настройку.

## Как читать журнал

`RequestLoggingMiddleware` добавляет `request.state.request_id` и заголовок `X-Request-ID` в ответ. По умолчанию идентификатор генерирует сервис. `trust_request_id=True` имеет смысл за шлюзом, который сам назначает этот заголовок. Если заголовок повторён или не прошёл проверку формата, идентификатор будет сгенерирован заново.

Для потокового ответа важна разница между отправкой заголовков и завершением тела. У запроса может быть код 200 и исход `disconnected`. Это означает, что приложение заметило отключение до окончания ответа. `incomplete` обозначает выход без последнего фрагмента, `failed` — исключение, `cancelled` — отмену задачи. Длительность в журнале измеряется в миллисекундах.

Успешные обращения к `/metrics` и [проверкам готовности](health.md) по умолчанию исключены из журнала запросов. Ответ 503 остаётся видимым. При наличии активного контекста трассировки в записях появляются `trace_id`, `span_id` и `trace_sampled`.

## Какие показатели смотреть вместе

| Вопрос | Метрики | Интерпретация |
|---|---|---|
| Успевает ли отправитель outbox? | `ddf.outbox.oldest_event.age`, `events.pending`, `publish.failures`, `publish.retries` | Рост возраста вместе с повторами указывает на проблему доставки. Проверьте получателя и задержку повторов |
| Насколько заполнены порции? | `ddf.outbox.batch.size`, `batch.duration`, `events.published` | Полные порции при растущем возрасте дают повод проверить пропускную способность |
| Почему клиент перестал получать сообщения? | `ddf.realtime.queue.overflows`, `messages.sent`, `messages.received` | Проверьте политику переполнения и скорость чтения клиента |
| Почему отклоняются подключения? | `ddf.realtime.connections.rejected`, `connections.active`, `connections.accepted`, `connections.closed`, `connection.duration` | Разделите отказы по `reason` и проверьте, как освобождаются слоты |
| Что происходит с ограничителем? | `ddf.rate_limit.decisions`, `decision.duration` | Сравните долю отказов по `outcome` со временем проверки по `algorithm` |
| Объединяются ли запросы? | `ddf.singleflight.calls`, `duration`, `result.size`, `failures`, `pubsub.reconnects` | Сравнивайте `leader` и `follower` отдельно по `backend`. В Redis-версии сначала срабатывает локальное объединение |

В каждой строке префикс первой метрики относится и к последующим. Например, полное имя счётчика повторов — `ddf.outbox.publish.retries`.

!!! note "Размер очереди outbox"
    Показатели очереди читаются из памяти процесса. Сбор метрик не выполняет запрос к БД. Пустая порция сбрасывает значения, а возраст при обработке зависит от захваченных сообщений. Если нужен размер всей очереди, получите его отдельным запросом с подходящей периодичностью и вызовите `record_backlog(pending=count, oldest_age_seconds=age)` из `ddf.application.outbox.metrics`. Несколько процессов могут видеть одну очередь, поэтому суммирование их оценок даст завышенное число.

Для меток выбирайте конечные наборы значений, например тип операции и результат. Идентификатор файла нужен при поиске конкретного запроса в журнале. В метриках он создаст отдельный временной ряд для каждого файла.
