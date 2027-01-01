# Сущности и объекты-значения

Пользователь сменил имя. Для системы это по-прежнему тот же пользователь с тем же `id`. Само имя можно заменить целиком. В DDF пользователя удобно моделировать как сущность (`Entity`), а имя как объект-значение (`Username`).

## Идентичность и граница агрегата

`Entity` выдаёт объекту UUIDv7, создаёт `created_at` и `updated_at` в UTC и хранит очередь [событий](events.md). При восстановлении из базы передайте сохранённые значения этих полей. Конструктор без `id` создаст новую идентичность.

`AggregateRoot` наследует `Entity`. Выбирайте его для объекта, через который меняются связанные данные. Например, у сессии загрузки есть список принятых частей. Если валидировать каждую часть отдельно, легко пропустить повтор номера. Сессия видит весь список и может проверить его целиком. Такой сценарий разбирается в [быстром старте](../getting-started/quickstart.md).

```python
from dataclasses import dataclass, replace

from ddf.domain.models import AggregateRoot
from ddf.domain.vo import Username


@dataclass(eq=False, kw_only=True)
class Profile(AggregateRoot):
    username: Username
    bio: str | None = None


profile = Profile(username=Username("Nina"))
renamed = replace(profile, username=Username("nina.photo"))
assert profile == renamed
assert profile.username != renamed.username
```

- `eq=False` оставляет сравнение и хеширование по `id` из `Entity`. Без этого аргумента `dataclass` создаст собственное сравнение полей. Для проверки изменений сравнивайте нужные поля явно.
- `kw_only=True` позволяет объявлять обязательные поля подкласса после полей базового класса со значениями по умолчанию.
- Прямое присваивание полю не обновляет `updated_at`. Доменный метод сам указывает момент изменения. Для простых правок есть две функции, показанные ниже.

!!! note "Удаление"

    Свойство `is_deleted` проверяет, заполнено ли `deleted_at`. Для мягкого удаления добавьте условия в чтение по ID, списки и ограничения уникальности. Вызов `delete` у стандартного SQLAlchemy-репозитория физически удаляет запись.

## Готовые значения

В `ddf.domain.vo` есть пять типов. Выберите тип по правилам конкретного поля.

| Тип | Что делает | Что проверяет приложение |
|---|---|---|
| `Email` | Проверяет синтаксис через `email-validator`, сохраняет нормализованный адрес. Домен доступен через `.domain` | Владение адресом, уникальность и правила входа |
| `Username` | Удаляет пробелы по краям, применяет NFKC и `casefold()`. Между буквами и цифрами допускает `.`, `_`, `-` | Длину, резервирование имён, ограничения на алфавиты. Префикс `@`, если разрешён в интерфейсе, снимает API |
| `FullName` | Нормализует пробелы, проверяет компоненты имени с русскими или латинскими буквами | Подходит ли форма «Фамилия Имя [Отчество]» пользователям продукта. Для свободного отображаемого имени часто достаточно строки |
| `Secret` | Хранит исходную строку, маскирует `str` и `repr`. Явное чтение через `get_secret_value()` | Границы передачи открытого значения |
| `SecretHash` | Хранит готовый хеш, маскирует `str` и `repr`. Явное чтение через `get_hashed_value()` | Вычисление хеша и проверку пароля средствами выбранной библиотеки |

```python
from ddf.domain.vo import Email, FullName, Secret, Username

assert Email("info@EXAMPLE.COM").domain == "example.com"
assert Username("  Nina.Photo ") == Username("nina.photo")
name = FullName.from_string("Орлова Нина Сергеевна")
assert name.short_name == "Нина Орлова"
assert name.initials == "Орлова Н. С."
assert str(Secret("sample")) == "******"
```

В словарях и множествах используйте один тип ключа. Например, преобразуйте все входящие адреса в `Email` перед поиском. Нормализация может изменить строку и её хеш.

!!! warning "Что попадёт в журнал"

    `dataclasses.asdict()` обходит поля объекта и может вернуть открытое значение даже при замаскированном `repr`. Составляйте запись журнала и содержимое публичного события по списку разрешённых полей. `SecretHash.matches()` сравнивает две уже рассчитанные строки через `hmac.compare_digest`. Для строк этот метод требует ASCII.

## Что меняется при PATCH

Клиент отправляет `{}`, `{"bio": null}` или `{"bio": "Снимаю кино"}`. Первый запрос оставляет описание как есть, второй удаляет, третий заменяет. Если на входе заменить все отсутствующие значения на `None`, эти намерения уже не различить.

| Помощник из `ddf.domain.utils` | Как пропустить поле | Что делает с `None` | Что возвращает |
|---|---|---|---|
| `apply_changes` | Не передавать или передать `None` | Пропускает | Ту же сущность |
| `apply_patch` | Не передавать или передать `UNSET` | Записывает явно | `bool`, изменилось ли хотя бы одно поле |

Обе функции обновляют `updated_at` только при реальном изменении. `apply_changes` сам берёт время в UTC. Для `apply_patch` передайте `now`, чтобы использовать одно время для изменения и события. В DIOS Media Intelligence `apply_changes` удобен при уточнении языка записи. Если язык определить не удалось, `None` сохранит ранее известное значение.

Продолжим пример с `Profile`. Pydantic различает переданные и отсутствующие поля через `model_fields_set`.

```python
from datetime import UTC, datetime

from pydantic import BaseModel, ConfigDict

from ddf.domain.types import UNSET, Unset
from ddf.domain.utils import apply_patch


class EditProfile(BaseModel):
    model_config = ConfigDict(extra="forbid")
    bio: str | None = None


def update_bio(profile: Profile, body: EditProfile, now: datetime) -> bool:
    bio: str | None | Unset = body.bio if "bio" in body.model_fields_set else UNSET
    return apply_patch(profile, bio=bio, now=now)


profile = Profile(username=Username("nina"), bio="Фотограф")
now = datetime.now(UTC)
assert not update_bio(profile, EditProfile(), now)
assert update_bio(profile, EditProfile(bio=None), now)
assert profile.bio is None
assert not update_bio(profile, EditProfile(bio=None), now)
```

Здесь `EditProfile` принадлежит HTTP-слою. В большом приложении передавайте в домен уже разобранные значения. Для нескольких разрешённых полей удобно использовать `body.model_dump(exclude_unset=True)`. Параметр `exclude_none=True` удалит и явные запросы на очистку.

!!! warning "Сначала проверка, затем изменение"

    Оба помощника присваивают значения последовательно. Они не проверяют тип и не откатывают уже сделанные присваивания при ошибке следующего поля. Сначала проверьте весь запрос и создайте объекты-значения. Никогда не передавайте произвольный словарь клиента в `**changes`. Поля вроде `id` и `deleted_at` тоже доступны через `setattr`.

## Когда писать отдельный метод

Если при смене имени нужно проверить статус аккаунта и выпустить одно событие на несколько правок, объедините это в `profile.update_profile(...)`. Внутри сначала проверьте правила, затем вызовите `apply_patch`. Регистрируйте событие только при `True`.

Ошибку значения, которое нельзя создать, удобно выразить через `ValueError`. Для нарушения правила агрегата есть `InvariantViolationError`, для недопустимого перехода из текущего состояния — `InvalidStateError` из `ddf.domain.exceptions`. Обе наследуют `DomainError` и предоставляют `error_code`, `status_code` и `details` для обработчика ошибок API.
