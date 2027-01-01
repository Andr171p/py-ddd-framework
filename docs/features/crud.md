# CRUD для справочников

`Crud` полезен для ресурсов с одинаковым порядком действий. Например, администратор создаёт метку, а затем редактирует её название. Обработчик определяет допустимое изменение, репозиторий сохраняет результат, `EventDispatcher` фиксирует транзакцию. Для команды с несколькими агрегатами и обязательной отправкой через [outbox](outbox.md) удобнее отдельная функция.

## Пример создания метки

```python
from dataclasses import dataclass
from uuid import UUID

from pydantic import BaseModel

from ddf.application.crud import Crud
from ddf.domain.models import Entity


@dataclass(kw_only=True)
class Label(Entity):
    name: str


class CreateLabel(BaseModel):
    name: str


class LabelResponse(BaseModel):
    id: UUID
    name: str


async def create_label(dto: CreateLabel, _options: None) -> Label:
    name = dto.name.strip()
    if not name:
        raise ValueError("Метка должна иметь название")
    return Label(name=name)


def label_service(repository, dispatcher):
    return Crud(
        repository=repository,
        dispatcher=dispatcher,
        to_response=lambda label: LabelResponse(id=label.id, name=label.name),
        create_handler=create_label,
    )
```

`await service.create(CreateLabel(name="  Документ  "))` вернёт ответ с именем `Документ`. `to_response` получает экземпляр из обработчика создания. Если ответ требует вычисленного базой поля, которого в экземпляре нет, используйте отдельную команду и прочитайте результат явно.

## Как расширить сценарий

| Метод | Что требуется |
| --- | --- |
| `read` | Репозиторий. При отсутствии сущности возникает `NotFoundError` |
| `create` | `create_handler(dto, options)` создаёт сущность |
| `update` | `update_handler(entity, dto, options)` применяет изменения и возвращает сущность |
| `delete` | `delete_handler(entity, options)` меняет состояние и возвращает сущность для `repository.update` |

Без соответствующего обработчика изменение вызовет `OperationNotAllowedError`. Удаление через `Crud` подходит для архивирования. Для физического удаления вызовите `repository.delete` в отдельной команде.

Если проверка доступа нужна для конкретного действия, передайте обёртку, например `update_wrapper=restrict_update`. Параметр `options` в этом примере содержит действующего пользователя.

```python
async def restrict_update(next_, label, dto, actor):
    if actor is None or not actor.can("labels:update"):
        raise PermissionError("Недостаточно прав")
    return await next_(label, dto, actor)
```

Обёртка получает уже загруженную сущность. Ограничивайте область поиска на уровне репозитория. При успешном вызове `next_` запись может быть уже зафиксирована. Проверки, способные отклонить команду, выполните до этого вызова.
