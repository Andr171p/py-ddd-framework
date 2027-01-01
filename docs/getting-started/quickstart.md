# Завершение загрузки за 15 минут

Браузер отправил файл и запросил завершение загрузки. Сервер принял запрос, но браузер не дождался ответа и отправил его повторно. Как избежать двух заданий на обработку файла? А если во второй раз браузер передал другой список частей?

В DIOS Media эти решения принимает `UploadSession.request_completion`. Соберём упрощённую версию без сервера, базы данных и брокера. Предположим, что клиент уже передал части в хранилище и получил для каждой строковый идентификатор содержимого (ETag).

## Задайте правило

| Что пришло | Ответ модели |
|---|---|
| Первый полный набор частей | Запомнить набор и зарегистрировать событие |
| Те же части в произвольном порядке | Подтвердить повтор без нового события |
| Другие части после принятия запроса | Сообщить о конфликте |
| Пропущенный или повторный номер части | Отклонить запрос до изменения состояния |

После [установки](installation.md) сохраните следующий блок в файл `demo.py`.

```python
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import ClassVar
from uuid import UUID

from ddf.domain.events import Event
from ddf.domain.exceptions import InvariantViolationError, InvalidStateError
from ddf.domain.models import AggregateRoot


type Parts = tuple[tuple[int, str], ...]


@dataclass(frozen=True, kw_only=True)
class CompletionRequested(Event):
    event_type: ClassVar[str] = "demo.upload.completion_requested"
    upload_id: UUID


@dataclass(eq=False, kw_only=True)
class Upload(AggregateRoot):
    part_count: int
    accepted: Parts | None = None

    def request_completion(self, parts: Parts, *, now: datetime) -> bool:
        ordered = tuple(sorted(parts))
        if self.accepted is not None:
            if self.accepted != ordered:
                raise InvalidStateError("Другой набор частей уже принят")
            return False

        numbers = tuple(number for number, _ in ordered)
        if self.part_count < 1 or numbers != tuple(range(1, self.part_count + 1)):
            raise InvariantViolationError("Проверьте номера частей")

        self.accepted = ordered
        self.updated_at = now
        self.register_event(CompletionRequested(upload_id=self.id, occurred_on=now))
        return True


def main() -> None:
    upload = Upload(part_count=2)
    parts = ((2, "etag-b"), (1, "etag-a"))
    for request in (parts, parts[::-1], ((1, "etag-a"), (2, "etag-c"))):
        try:
            changed = upload.request_completion(request, now=datetime.now(UTC))
        except InvalidStateError as error:
            print(error.message)
            continue

        events = [event.event_type for event in upload.collect_events()]
        print(changed, events)


if __name__ == "__main__":
    main()
```

## Проверьте результат

```shell
uv run python demo.py
```

```text
True ['demo.upload.completion_requested']
False []
Другой набор частей уже принят
```

При первом вызове модель сортирует пары по номеру и запоминает результат. При повторе порядок пар меняется, но после сортировки набор совпадает. В третьем запросе ETag второй части изменился. Если бы мы проверяли только факт предыдущего запроса, клиент получил бы подтверждение на другой файл.

`register_event` кладёт событие в память объекта. Итератор `collect_events()` извлекает события по мере обхода. В демонстрации мы выводим их в терминал. В приложении эту очередь прочитает код сохранения событий, поэтому не обходите её заранее для отладки.

## Проверьте отказ

Добавьте в соседний файл `test_demo.py` проверку того, что после ошибки клиент может исправить запрос.

```python
from datetime import UTC, datetime

import pytest

from demo import Upload
from ddf.domain.exceptions import InvariantViolationError


def test_missing_part_can_be_retried():
    upload = Upload(part_count=2)
    now = datetime.now(UTC)
    with pytest.raises(InvariantViolationError):
        upload.request_completion(((2, "b"),), now=now)

    assert upload.accepted is None
    assert list(upload.collect_events()) == []
    assert upload.request_completion(((1, "a"), (2, "b")), now=now)
    assert len(list(upload.collect_events())) == 1
```

```shell
uv run --with pytest python -m pytest -q test_demo.py
```

## Что меняется при работе через HTTP

В примере оба запроса приходят в один объект. Два процесса API могут одновременно получить из базы две копии загрузки с `accepted=None`. Тогда **оба** вызова вернут `True`. Условия в Python не защищают от такой гонки.

В приложении зафиксируйте изменение и событие в одной транзакции.

1. В `application` проверьте владельца загрузки и прочитайте актуальную запись с блокировкой через `read_for_update`. При редких конфликтах можно использовать проверку версии при записи.
2. Передайте модели пары из запроса и текущее время. Если метод вернул `False`, верните уже принятое состояние, завершив транзакцию и освободив блокировку.
3. При `True` сохраните загрузку и перенесите её события в [outbox](../features/outbox.md) через `save_events_to_outbox`. Оба хранилища должны работать в одной сессии БД. Зафиксируйте изменения один раз.
4. Отдельный обработчик сверит части с хранилищем и завершит сборку файла. До этого момента клиенту можно сообщить, что запрос принят. Обработчик должен переносить повторную доставку одного события.

Как разделить код между пакетами, показано в [структуре проекта](project-structure.md). Пример проверки двух одновременных запросов есть в [рекомендациях по тестированию](../best-practices/index.md).
