# Конкурентное изменение состояния

Пользователь открыл форму импорта в двух вкладках. В первой исправил кодировку, во второй подтвердил старый вариант. Простая пара `get` и `set` может затереть исправление. В `StateStore[T]` вместе со значением хранится ревизия. Если с момента чтения кто-то успел записать новый вариант, хранилище отклонит сохранение.

| Что требуется | Чем воспользоваться |
|---|---|
| Повторно читать данные, которые можно загрузить заново | [Cache](caching.md) |
| Проверять актуальность одного снимка при записи | `StateStore` |
| Согласованно создать несколько записей и событие | [Репозитории и Unit of Work](../concepts/persistence.md) |
| Один раз выполнить несколько совпавших по времени чтений | [SingleFlight](singleflight.md) |

## Пример с двумя вкладками

`State[T]` содержит значение `value`, непрозрачный идентификатор `revision` типа UUID и абсолютный срок `expires_at`. Сравнивать ревизии можно только на равенство. При повторном создании ключа даже с тем же содержимым ревизия будет другой.

```mermaid
sequenceDiagram
    participant A as Первая вкладка
    participant S as StateStore
    participant B as Вторая вкладка
    A->>S: get
    S-->>A: Снимок R1
    B->>S: get
    S-->>B: Снимок R1
    A->>S: replace с R1
    S-->>A: Снимок R2
    B->>S: replace с R1
    S-->>B: StateConflictError
    B->>S: get
    S-->>B: Снимок R2
```

Запустите пример в одном процессе. Вторая вкладка обнаружит конфликт, а исправление первой сохранится.

```python
import asyncio
from dataclasses import dataclass, replace
from datetime import UTC, datetime, timedelta

from ddf.application.state import StateStore
from ddf.application.state.exceptions import StateConflictError
from ddf.infra.state.in_memory import InMemoryStateStore


@dataclass(frozen=True)
class ImportDraft:
    encoding: str
    confirmed: bool = False


async def edit(drafts: StateStore[ImportDraft]) -> None:
    key = "imports:acme:42"
    deadline = datetime.now(UTC) + timedelta(minutes=15)
    first = await drafts.add(key, ImportDraft("utf-8"), expires_at=deadline)
    second = await drafts.get(key)
    assert second is not None

    saved = await drafts.replace(
        key, replace(first.value, encoding="cp1251"), revision=first.revision
    )
    try:
        await drafts.replace(
            key, replace(second.value, confirmed=True), revision=second.revision
        )
    except StateConflictError:
        print("Настройки изменились. Проверьте их ещё раз.")

    assert await drafts.get(key) == saved
    assert saved.expires_at == deadline
    await drafts.delete(key, revision=saved.revision)


if __name__ == "__main__":
    asyncio.run(edit(InMemoryStateStore()))
```

В HTTP API передавайте клиенту ревизию вместе с формой. При подтверждении используйте **ревизию, которую видел пользователь**. Если прямо перед сохранением заново прочитать запись и подставить её свежую ревизию к старым данным формы, защита от потери изменений исчезнет. Проверяйте право на изменение отдельно от ревизии.

## Когда несколько процессов работают с одним черновиком

Для тестов и одного цикла событий достаточно `InMemoryStateStore`. Он копирует данные через `deepcopy`, поэтому изменения вложенного списка в прочитанном снимке не меняют хранилище. Проверьте, что ваши типы допускают копирование. Перезапуск процесса уничтожает все записи.

Между репликами используйте `RedisStateStore`. Подставьте его в предыдущий пример вместо локального адаптера. Запускайте на отдельном тестовом Redis со свободным ключом.

```python
from redis.asyncio import Redis

from ddf.infra.serialization import OrJsonSerializer
from ddf.infra.state.redis import RedisStateStore


async def run_redis() -> None:
    async with Redis(decode_responses=False) as redis:
        drafts = RedisStateStore(redis, OrJsonSerializer(ImportDraft))
        await edit(drafts)
```

Ключ передаётся адаптеру целиком. Включайте в него сервис, область данных и идентификатор объекта. Не используйте тот же ключ для обычного кэша. В Redis запись занимает один хеш с бинарной ревизией, сериализованным значением и сроком. Проверку ревизии и запись объединяет Lua-скрипт. Сериализация выполняется приложением, поэтому хранилище не знает полей модели и заменяет значение целиком.

## Сроки и отказы

| Случай | Поведение и действие приложения |
|---|---|
| Ключ свободен | `add` создаёт снимок. Без `expires_at` он бессрочный. Передавайте будущее время с часовым поясом, иначе получите `ValueError` |
| Ключ уже занят | `StateAlreadyExistsError`. Определите, продолжать ли существующий процесс |
| Запись истекла или удалена | `get` вернёт `None`, а `replace` и `delete` вызовут `StateNotFoundError`. Предложите начать заново |
| Кто-то изменил запись | `StateConflictError` при `replace` или `delete`. Перечитайте значение и заново проверьте условия |
| Redis недоступен | Возникает ошибка клиента Redis. Не трактуйте её как отсутствие записи |

`replace` сохраняет исходный срок. Пять изменений за минуту до истечения оставят пользователю максимум ту же минуту. Redis выставляет абсолютный срок с точностью до миллисекунд, поэтому часы приложения и Redis должны быть согласованы.

!!! warning "Граница атомарности"
    Если по подтверждению создаётся платное задание в PostgreSQL, успешная замена снимка не гарантирует создание задания. Процесс может завершиться между записями. Храните окончательное решение и задание в одной транзакции с уникальным идентификатором импорта. При потере ответа сначала проверьте, появилось ли задание. Повторять внешний вызов вслепую нельзя.
