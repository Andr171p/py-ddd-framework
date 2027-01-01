import orjson
from pydantic import TypeAdapter


class OrJsonSerializer[T]:
    """Кодирует данные в JSON и восстанавливает указанный тип через Pydantic."""

    def __init__(self, target_type: type[T]) -> None:
        self._adapter = TypeAdapter(target_type)

    def dumps(self, value: T) -> bytes:
        """Преобразовать значение в байты JSON."""
        plain_obj = self._adapter.dump_python(value, mode="json")
        return orjson.dumps(plain_obj)

    def loads(self, value: bytes) -> T:
        """Прочитать JSON и проверить данные по схеме целевого типа."""
        plain_obj = orjson.loads(value)
        return self._adapter.validate_python(plain_obj)
