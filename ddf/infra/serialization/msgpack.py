import msgpack
from pydantic import TypeAdapter


class MsgpackSerializer[T]:
    """Кодирует данные в MessagePack и восстанавливает указанный тип через Pydantic."""

    def __init__(self, target_type: type[T]) -> None:
        self._adapter = TypeAdapter(target_type)

    def dumps(self, value: T) -> bytes:
        cleaned_data = self._adapter.dump_python(value, mode="json")
        return msgpack.dumps(cleaned_data, use_bin_type=True)

    def loads(self, value: bytes) -> T:
        raw_data = msgpack.loads(value, use_list=True)
        return self._adapter.validate_python(raw_data)
