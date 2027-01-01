# Контекст выполнения

Когда пользователь завершает загрузку, запрос HTTP, запись в базе и фоновая отправка события происходят в разное время. Чтобы связать их при разборе сбоя, запишите один `correlation_id`. Если от значения зависит само решение, например право на файл, передайте его явным аргументом в сценарий.

```python
from uuid import uuid7

from ddf.application.context import extend_context, get_context, get_context_value, use_context

request_id = str(uuid7())
with use_context({"correlation_id": request_id, "source": "http"}):
    with extend_context({"operation": "finish_upload"}):
        metadata = get_context()
        assert metadata["correlation_id"] == request_id
    assert get_context_value("operation") is None
assert get_context_value("correlation_id") is None
```

`use_context` устанавливает новый словарь, `extend_context` перекрывает только переданные поля. При выходе из блока прежние значения восстанавливаются даже при исключении. `get_context` возвращает поверхностную копию. Вложенный список остаётся общим, поэтому для метаданных удобнее строки, числа и другие простые неизменяемые значения.

## Что увидит другая задача

Новая задача `asyncio` наследует контекст в момент создания. Если фоновая операция переживёт HTTP-запрос, в ней может остаться идентификатор первого запроса. Для [SingleFlight](../features/singleflight.md) это особенно важно. Общее вычисление не должно выбирать пользователя или организацию из контекста первого участника.

При передаче сообщения в другой процесс переносите метаданные явно. `save_events_to_outbox` сохраняет снимок контекста вместе с сообщением. При приёме используйте новый блок `use_context`, заполнив его разрешёнными полями из сообщения. Не добавляйте токены, пароли и объекты соединений. Для записи в JSON удобно заранее привести идентификаторы к строкам.

[HTTP-журнал](../features/observability.md) использует контекст `structlog`. Чтобы связать его с записью outbox, в обработчике можно взять `request.state.request_id` и передать его в `use_context` как `correlation_id`.
