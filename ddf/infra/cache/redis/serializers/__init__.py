"""Старый путь импорта. Для нового кода используйте ddf.infra.serialization."""

from ddf.infra.serialization import MsgpackSerializer, OrJsonSerializer, Serializer

__all__ = ["MsgpackSerializer", "OrJsonSerializer", "Serializer"]
