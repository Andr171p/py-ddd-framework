# Как сократить повторные чтения

Каталог выводит карточку медиафайла на нескольких страницах. Для карточки допустимо короткое отставание названия. Перед выдачей ссылки на файл сервис отдельно проверяет доступ. Разберём два способа сократить число чтений.

## Декоратор репозитория

`CachedRepository` подходит для чтения по UUID, если в кэш можно поместить сущность целиком. В примере `repo` уже привязан к текущей сессии, клиент Redis принадлежит приложению.

```python
from dataclasses import dataclass

from redis.asyncio import Redis

from ddf.application.repositories import Repository
from ddf.domain.models import Entity
from ddf.infra.cache import CachedRepository
from ddf.infra.cache.redis import RedisCache
from ddf.infra.serialization import OrJsonSerializer


@dataclass(kw_only=True, eq=False)
class Card(Entity):
    title: str


def cached_cards(repo: Repository[Card], redis: Redis) -> CachedRepository[Card]:
    cache = RedisCache(redis, OrJsonSerializer(Card), ttl=60)
    return CachedRepository(repo, cache, prefix="media:card:v1")
```

| Вызов | Поведение декоратора |
|---|---|
| `read(id)` | Проверяет ключ `media:card:v1:<id>`. При промахе читает репозиторий и сохраняет найденную запись |
| `create(entity)` | Сразу записывает результат в кэш |
| `update(entity)` и `delete(id)` | После вызова репозитория удаляет ключ |
| `exists(id)`, `find` | Обращается к репозиторию |

!!! warning "Граница транзакции"
    Вызов `repo.create` может завершиться до `uow.commit()`. Если транзакция откатится, запись в Redis останется. При преждевременном удалении ключа соседний запрос может заново положить старую версию. Для важных изменений пишите через исходный репозиторий и организуйте сброс кэша после фиксации, при необходимости через [outbox](transactional-outbox.md). Пока событие в пути, чтение может вернуть старые данные.

## Когда сразу много запросов промахиваются

После истечения популярной карточки все запросы могут одновременно обратиться к БД. Ниже загрузчик объединяет их внутри процесса. Экземпляры `cache` и `flight` создаются при запуске. Функция `load` открывает собственную сессию на время общего чтения, чтобы отмена первого HTTP-запроса не закрыла её у остальных.

```python
from collections.abc import Awaitable, Callable
from uuid import UUID

from ddf.application.cache import Cache
from ddf.application.concurrency import SingleFlight


async def read_card(
    card_id: UUID,
    *,
    load: Callable[[UUID], Awaitable[Card]],
    cache: Cache[Card],
    flight: SingleFlight[Card],
) -> Card:
    key = f"media:card:v1:{card_id}"
    cached = await cache.get(key)
    if cached is not None:
        return cached

    async def fill() -> Card:
        cached = await cache.get(key)
        if cached is not None:
            return cached
        card = await load(card_id)
        await cache.set(key, card, ttl=60)
        return card

    return await flight.run(key, fill)
```

Зачем второй `get`? Между первым промахом и началом `fill` другая реплика уже могла заполнить кэш. Вторая проверка экономит чтение из БД ценой одного дополнительного обращения к кэшу на группу.

Проверяйте доступ участника до вызова. Если ответ меняется в зависимости от организации, языка или границы видимой истории, учтите эти параметры в ключе либо вынесите персонализацию за пределы общей загрузки. [SingleFlight](../features/singleflight.md) возвращает всем участникам один результат.
