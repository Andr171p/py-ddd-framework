# Поиск с фильтром в FastAPI

В административной таблице нужны составные условия. Для поиска подойдёт `POST /users/search` с [деревом фильтров](../features/dsl.md) в теле. Страница и порядок записей остаются параметрами URL.

Используем модель `User` и репозиторий из [раздела SQLAlchemy](../features/sqlalchemy.md). Приложение предоставляет `get_user_repository` с уже ограниченной областью данных и проверяет права доступа к маршруту. Для внешнего API проецируем только нужные поля.

```python
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from ddf.application.dsl import Expression
from ddf.application.dtos import Page, PaginationQuery, Sort
from ddf.application.dtos.sorting import parse_sort_query_param

router = APIRouter()
SORT_FIELDS = {"createdAt": "created_at", "id": "id"}


class UserSummary(BaseModel):
    id: UUID
    status: str


@router.post("/users/search")
async def search_users(
    query: Expression,
    pagination: PaginationQuery,
    sort: str = "-createdAt",
    repository: UserRepository = Depends(get_user_repository),
) -> Page[UserSummary]:
    try:
        requested = parse_sort_query_param(sort)
        field = SORT_FIELDS.get(requested.field)
        if field is None:
            raise ValueError("Недоступная сортировка")
        order = Sort(field=field, direction=requested.direction)
        page = await repository.find(pagination, query=query, sort=order)
    except ValueError as exc:
        raise HTTPException(422, "Проверьте фильтр, сортировку и курсор") from exc

    return page.map(lambda user: UserSummary(id=user.id, status=user.status))
```

Запрос на `POST /users/search?pagination=cursor&size=25&sort=-createdAt` с телом

```json
{"field": "status", "op": "$eq", "value": "active"}
```

вернёт первую страницу активных пользователей. Клиент передаёт `meta.next_cursor` в следующем запросе с теми же условиями. `page.map` сохраняет метаданные страницы.

Для этого примера ограничьте `filter_whitelist` полем `status` и проверьте допустимость операторов и значений перед обращением к репозиторию. В тестах проверьте фильтр по скрытому полю внутри `$or`, пустой параметр `sort` и курсор, полученный при другой сортировке.
