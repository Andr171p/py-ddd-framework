# Пагинация и сортировка

`Repository.find` возвращает `Page[T]`. В `items` находятся элементы страницы, в `meta` — сведения о переходе к следующей. Для преобразования сущностей в ответы API используйте `page.map(convert)`.

=== "Таблица с номерами страниц"

    ```http
    GET /users?pagination=offset&page=3&size=25
    ```

    `OffsetPagination` подходит для административных таблиц с переходом на произвольную страницу. Адаптер выполняет `COUNT` и `LIMIT/OFFSET`. В `meta` приходят `page`, `size`, `total`, `pages`, `has_next` и `has_prev`. При большом смещении базе приходится пропускать много строк. Вставки между запросами могут смещать границы страниц.

=== "Лента или экспорт"

    ```http
    GET /events?pagination=cursor&size=50
    ```

    `CursorPagination` запрашивает на одну строку больше, чтобы вычислить `has_next` без полного подсчёта. Если есть продолжение, передайте `meta.next_cursor` в параметре `cursor`. Не меняйте сортировку и фильтры между страницами. Адаптер проверяет совпадение поля и направления сортировки. Сам курсор не хранит ограничения доступа.

В SQLAlchemy по умолчанию действует `ORDER BY id DESC`. Для курсора также поддерживаются `created_at` и `updated_at`. При одинаковых метках времени строки различаются по `id`, например `ORDER BY created_at DESC, id DESC`. Подберите соответствующий индекс. Если `updated_at` меняется во время экспорта, строка может перейти через границу уже прочитанной страницы. Для воспроизводимого экспорта потребуется зафиксировать набор данных.

## HTTP и прикладной код

`PaginationQuery` из `ddf.application.dtos` подключается к FastAPI как параметр обработчика. По умолчанию выбираются `offset`, первая страница и 50 записей. Максимум — 100. У моделей `OffsetPagination()` и `CursorPagination()` при создании из Python размер по умолчанию равен 10. Укажите его явно, когда от этого зависит число запросов.

```python
from ddf.application.dtos import CursorPagination
from ddf.application.dtos.sorting import parse_sort_query_param
from ddf.application.utils import iterate_batches


async def export_ids(users):
    async for batch in iterate_batches(
        users,
        initial_pagination=CursorPagination(size=100),
        sort=parse_sort_query_param("created_at:asc"),
    ):
        for user in batch:
            yield user.id
```

`iterate_batches` получает следующую порцию только после обработки предыдущей. Для ручного перехода есть `next_pagination(pagination, page.meta)`. Сначала проверьте `page.meta.has_next`.

`parse_sort_query_param` понимает формы `name`, `-name`, `name:desc`. Список полей фильтрации не ограничивает сортировку. Пример сопоставления публичных имён с колонками приведён в [рецепте поиска](../recipes/dsl-endpoint.md).
