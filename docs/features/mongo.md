# Репозиторий MongoDB

Если каталог уже хранится в MongoDB и приложение читает карточку целиком, можно оставить существующую коллекцию. `MongoRepository` принимает асинхронную коллекцию PyMongo. Модель документа задаёт формат BSON, преобразователь переводит её в доменную сущность. Для транзакций с [outbox](outbox.md) в PostgreSQL используйте [адаптер SQLAlchemy](sqlalchemy.md).

## Карточка записи

Подключите дополнение `mongo` при [установке](../getting-started/installation.md). В примере коллекция хранит название записи и длительность. `MongoEntityMixin` задаёт стандартные поля сущности. Здесь мы объявляем их явно, чтобы требовать идентификатор и даты из исходной записи. Остальные имена полей преобразуются в camelCase.

```python
from dataclasses import dataclass

from pydantic import UUID7, AwareDatetime, Field
from pymongo import IndexModel

from ddf.domain.models import Entity
from ddf.infra.database.mongo import MongoBaseModel, MongoRepository


@dataclass(kw_only=True, eq=False)
class Recording(Entity):
    title: str
    duration_sec: int


class Document(MongoBaseModel):
    __collection_name__ = "recordings"
    __indexes__ = [IndexModel([("durationSec", 1), ("_id", 1)])]

    id: UUID7 = Field(alias="_id")
    created_at: AwareDatetime
    updated_at: AwareDatetime
    deleted_at: AwareDatetime | None = None
    title: str
    duration_sec: int


class Mapper:
    def to_model(self, entity: Recording, /, **kwargs: object) -> Document:
        return Document.model_validate(entity)

    def from_model(self, model: Document, /, **kwargs: object) -> Recording:
        return Recording(**model.model_dump())


class Recordings(MongoRepository[Recording, Document]):
    model = Document
    data_mapper = Mapper()
    filter_whitelist = {"title": "title", "duration": "durationSec", "id": "_id"}


item = Recording(title="Интервью", duration_sec=240)
doc = Mapper().to_model(item)
assert doc.model_dump(by_alias=True)["durationSec"] == 240
assert Mapper().from_model(doc).id == item.id
```

`filter_whitelist` сопоставляет разрешённые имена [фильтров](dsl.md) с физическими полями. Индекс указывается в именах BSON. Если в существующей коллекции `_id` имеет тип `ObjectId`, пример с UUIDv7 потребует изменения модели и схемы идентификаторов.

## Подключение

```python
from pymongo import AsyncMongoClient
from ddf.infra.database.mongo import initialize_mongo_models


async def example(uri: str) -> None:
    async with AsyncMongoClient(uri, uuidRepresentation="standard", tz_aware=True) as client:
        db = client["demo"]
        await initialize_mongo_models(db, [Document])
        records = Recordings(db[Document.__collection_name__])
        created = await records.create(item)
        assert await records.exists(created.id)
```

Функция предназначена для пробного запуска. В сервисе держите клиент открытым до остановки процесса. `MongoConfig` собирает URI из переменных с префиксом `MONGO_`. `initialize_mongo_models` создаёт объявленные индексы. Если сервису запрещено менять схему, выполните этот шаг при развёртывании.

## Ограничения записи

`update` заменяет документ целиком через `replace_one(..., upsert=True)`. Пропущенные поля исчезнут, а удалённый документ может появиться снова. Передавайте полную модель. Если два редактора должны увидеть конфликт, реализуйте отдельную условную запись по идентификатору и ревизии.

`delete` физически удаляет запись. Наличие поля `deleted_at` само по себе не включает мягкое удаление. `get_by_ids` использует `$in` без сортировки. Для выдачи в порядке входного списка соберите индекс по `id` и восстановите порядок явно.
