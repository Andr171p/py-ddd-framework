# SQLAlchemy и конкурентные изменения

Установите набор зависимостей `sqlalchemy`. Адаптеры DDF работают с `AsyncSession`. Приложение создаёт движок, управляет сессиями и выполняет миграции.

## Модель, преобразование и репозиторий

Пример описывает пользователя одновременно в терминах приложения и базы. Домен работает с `Email`, таблица хранит строку. В обеих моделях есть поле `version` для проверки конкурентных изменений.

```python
from dataclasses import dataclass

from sqlalchemy.orm import Mapped, mapped_column

from ddf.domain.models import Entity
from ddf.domain.vo import Email
from ddf.infra.database.sqlalchemy import (
    Base, DataMapper, EntityMixin, SqlAlchemyRepository, update_versioned,
)


@dataclass(kw_only=True)
class User(Entity):
    email: Email
    status: str = "active"
    version: int = 1


class UserRow(EntityMixin, Base):
    __tablename__ = "users"

    email: Mapped[str] = mapped_column(unique=True)
    status: Mapped[str]
    version: Mapped[int] = mapped_column(default=1)


class UserMapper(DataMapper[User, UserRow]):
    def to_model(self, entity: User) -> UserRow:
        return UserRow(
            id=entity.id, email=str(entity.email), status=entity.status,
            created_at=entity.created_at, updated_at=entity.updated_at,
            deleted_at=entity.deleted_at, version=entity.version,
        )

    def from_model(self, model: UserRow) -> User:
        return User(
            id=model.id, email=Email(model.email), status=model.status,
            created_at=model.created_at, updated_at=model.updated_at,
            deleted_at=model.deleted_at, version=model.version,
        )


class UserRepository(SqlAlchemyRepository[User, UserRow]):
    model = UserRow
    data_mapper = UserMapper()
    filter_whitelist = ("email", "status", "createdAt")

    async def update(self, entity: User) -> None:
        await update_versioned(
            self._session, entity, data_mapper=self.data_mapper, model_cls=self.model
        )
```

`Base` даёт реестр моделей. Именно `EntityMixin` добавляет первичный ключ `id` и метки `created_at`, `updated_at`, `deleted_at`. Для генерации UUIDv7 в Python используется `uuid.uuid7`. В схеме задано значение по умолчанию `uuid_generate_v7()`. До создания таблицы убедитесь, что в PostgreSQL есть функция с таким именем, или задайте собственный столбец `id`.

Проверьте преобразование модели в обе стороны. Особое внимание уделите версиям, временным меткам и необязательным полям. `create` записывает объект через `flush` и возвращает сущность, восстановленную из строки. События создания остаются в исходном объекте. Передайте именно его в `save_events_to_outbox`.

Встроенные `find` и `read` сами не исключают удалённые записи и не ограничивают выборку организацией. Условия доступа должны применяться независимо от параметров [фильтра](dsl.md). Для списка со сложным составом полей может быть проще написать отдельную функцию чтения.

## Как два запроса изменяют одну строку

=== "Редкие конфликты"

    Два редактора открыли профиль версии 7. Первый сохраняет изменения и получает версию 8. Второй по-прежнему передаёт версию 7. В приведённом выше `update` запрос содержит условия на `id` и `version`. Если строка исчезла или успела измениться, возникает `ConcurrentModificationError` из `ddf.application.exceptions`.

    Откатите транзакцию. Для интерактивного редактирования верните конфликт и предложите обновить данные. Если между открытием формы и сохранением проходит время, клиент должен передать ожидаемую версию, которую нужно сопоставить с загруженной. Повторное чтение только во время сохранения не выявит изменений, произошедших до запроса.

    `update_versioned` меняет версию и `updated_at` объекта ещё до фиксации. После отката перечитайте данные. Метод обновляет подходящие столбцы, а не связи ORM. Управляемые другой операцией поля исключите через `exclude=frozenset({"last_seen_at"})`. Базовый `update` использует `merge` без проверки версии.

=== "Нужна блокировка строки"

    Когда решение зависит от текущего состояния строки, загрузите её через `read_for_update` в начале короткой транзакции. Например, в Messenger (`infra/database/repositories/conversations.py`) при выдаче очередного номера события блокируется запись конкретного чата. Два запроса к одному чату ждут друг друга, разные чаты не делят эту строку.

    `read_for_share` удерживает разделяемую блокировку. Для распределения работы между процессами есть `read_for_update(uid, skip_locked=True)`. В этом режиме `None` может означать, что строку занял соседний процесс. Для проверки существования ресурса такой ответ неоднозначен.

Не выполняйте длительную загрузку файла или сетевой запрос под блокировкой. Если меняете несколько строк, выбирайте их в одинаковом порядке во всех командах. Подробнее о [границе транзакции](../concepts/persistence.md).
