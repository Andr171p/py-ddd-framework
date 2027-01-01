# Ограничение частоты и параллелизма

При восстановлении сети клиент может открывать десятки WebSocket-соединений за минуту. Часть из них останется активной часами. Лимит попыток сдерживает волну переподключений, но сам по себе не ограничивает число занятых соединений.

| Задача | Компонент | Что происходит при отказе |
|---|---|---|
| Не больше 10 попыток за минуту | `RateLimiter` | `RateLimitResult.allowed` равен `False`, можно подсказать время повтора |
| До 5 активных соединений пользователя | `ConcurrencyLimiter` | `acquire` возвращает `None`, свободных мест нет |
| Один запрос к базе для нескольких читателей одной страницы | [SingleFlight](singleflight.md) | Участники ждут общий результат |

[WebSocket API](realtime.md) в DDF применяет первые две проверки последовательно. В Messenger и Media Intelligence при сборке приложения используются отдельные префиксы Redis, чтобы сервисы не расходовали лимит друг друга.

## Как выбрать алгоритм подсчёта запросов

=== "Фиксированное окно"

    `FixedWindowPolicy(limit=10, window=timedelta(minutes=1))` обнуляет счётчик на границе каждой минуты по времени Redis. Десять запросов в последнюю секунду и ещё десять в первую секунду следующей минуты пройдут. Подходит для простого ограничения попыток подключения, когда такой всплеск допустим.

=== "Скользящее окно"

    `SlidingWindowPolicy(limit=10, window=timedelta(minutes=1))` учитывает текущее окно и взвешенную часть предыдущего. Если в прошлой минуте было восемь запросов, то через 15 секунд от неё останется вклад в шесть запросов. При двух новых запросах занято восемь единиц из десяти. Нагрузка на границе сглаживается. Это оценка по двум счётчикам, точного журнала за последние 60 секунд нет.

=== "Пополняемый запас"

    `TokenBucketPolicy(capacity=20, refill_rate=2)` разрешает короткую серию до 20 единиц из полного запаса. Дальше доступно в среднем две единицы в секунду, а максимум остаётся равным 20. Удобно для сообщений в чате, где человек может отправить несколько реплик подряд.

## Вызов из приложения

Допустим, поиск по архиву расходует три единицы, а обычный поиск одну. Общий ключ даёт пользователю один запас на оба действия. Включите организацию в ключ, если у человека должен быть независимый бюджет в каждом рабочем пространстве.

```python
from uuid import UUID

from ddf.ratelimit import RateLimiter, RateLimitResult, TokenBucketPolicy

search_policy = TokenBucketPolicy(capacity=20, refill_rate=2)


async def admit_search(
    limiter: RateLimiter, org_id: UUID, user_id: UUID, *, archive: bool
) -> RateLimitResult:
    return await limiter.acquire(
        f"search:{org_id}:{user_id}",
        search_policy,
        cost=3 if archive else 1,
    )
```

`cost` должен быть целым числом от единицы до полной ёмкости. Если запрос заведомо никогда не поместится в лимит, DDF выдаст `ValueError`. Проверяйте `result.allowed` до начала работы. `remaining` измеряется в единицах, а `retry_after` указывает оценку задержки. За время ожидания бюджет может потратить другой клиент.

В Redis проверка и списание по одному ключу объединены в Lua-скрипт. В имя ключа входит отпечаток алгоритма и параметров. Изменение лимита при развёртывании создаст отдельный счётчик. Если разные реплики временно используют разные политики, квота окажется разделена. Две успешные проверки разных ключей также не образуют транзакцию. Например, отказ по квоте организации не вернёт единицу, уже потраченную пользователем.

## FastAPI

Пример ограничивает все HTTP-запросы по адресу клиента и отдельно защищает дорогой маршрут. Функция `current_user_id` приходит из приложения. Она должна вернуть строковый идентификатор после проверки учётных данных.

```python
from contextlib import asynccontextmanager
from datetime import timedelta

from fastapi import Depends, FastAPI, Request
from redis.asyncio import Redis

from ddf.ratelimit import SlidingWindowPolicy, TokenBucketPolicy
from ddf.ratelimit.fastapi import RateLimitMiddleware, rate_limit
from ddf.ratelimit.redis import RedisRateLimiter


def client_ip(request: Request) -> str:
    if request.client is None:
        raise RuntimeError("Client address unavailable")
    return request.client.host


def create_app(redis_url: str, current_user_id, search) -> FastAPI:
    @asynccontextmanager
    async def lifespan(app: FastAPI):
        async with Redis.from_url(redis_url) as redis:
            app.state.rate_limiter = RedisRateLimiter(redis, prefix="catalog:rl")
            yield

    app = FastAPI(lifespan=lifespan)
    app.add_middleware(
        RateLimitMiddleware,
        name="ip",
        policy=SlidingWindowPolicy(limit=300, window=timedelta(minutes=1)),
        identity=client_ip,
        exclude_paths=("/health", "/metrics"),
    )
    check = rate_limit(
        "search",
        TokenBucketPolicy(capacity=20, refill_rate=2),
        identity=current_user_id,
    )
    app.add_api_route("/search", search, methods=["GET"], dependencies=[Depends(check)])
    return app
```

Оба механизма читают `app.state.rate_limiter`. При отказе они возвращают HTTP 429 с `Cache-Control: no-store` и, если задержка известна, `Retry-After` в секундах. Сетевой сбой Redis вызывает исключение, поэтому поведение сервиса при таком сбое нужно выбрать отдельно.

Промежуточный обработчик пропускает `OPTIONS`, WebSocket и точные пути из `exclude_paths`. Если нужны заголовки CORS и для отказов, подключите `CORSMiddleware` последним, чтобы он оборачивал проверку лимита. За обратным прокси проверьте, какой адрес видит приложение. Если все клиенты видны под адресом прокси, они потратят один бюджет.

## Как ограничить число занятых ресурсов

Две реплики сервиса могут одновременно обрабатывать задания одной организации. Чтобы ограничить суммарное число коротких запросов к внешнему декодеру, используйте одинаковый префикс Redis и одинаковый ключ для обеих реплик.

```python
import asyncio
from datetime import timedelta

from ddf.application.limits import ConcurrencyLimiter, ConcurrencyPolicy


class DecoderBusy(Exception):
    pass


async def decode(limiter: ConcurrencyLimiter, org_id: str, request):
    lease = await limiter.acquire(
        f"decoder:{org_id}",
        ConcurrencyPolicy(limit=3, lease_ttl=timedelta(seconds=30)),
    )
    if lease is None:
        raise DecoderBusy()

    try:
        async with asyncio.timeout(10):
            return await request()
    finally:
        await lease.release()
```

Создайте адаптер через `RedisConcurrencyLimiter(redis, prefix="media:active")` из `ddf.infra.limits.concurrency.redis`. Получение места не ставит запрос в очередь. Приложение само выбирает, отложить задание или вернуть отказ.

При падении процесса место освободится по истечении `lease_ttl`. Долгие операции должны периодически вызывать `await lease.renew()` и завершать работу при потере аренды. Если внешний сервис продолжает обработку после отмены локальной задачи, суммарная нагрузка всё же может превысить лимит. При строгой квоте нужен контроль и на стороне исполнителя.
