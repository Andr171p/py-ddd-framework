from typing import Self

import hmac
from dataclasses import dataclass, field


@dataclass(frozen=True, slots=True)
class SecretHash:
    """Хеш чувствительных данных (пароля, токена или кода подтверждения).

    Маскирует содержимое при выводе в строку, логах и отладке (`str`, `repr`),
    предотвращая случайную утечку хеша в tracebacks и журналы событий.
    """

    value: str = field(repr=False)

    def __post_init__(self) -> None:
        if not self.value or self.value != self.value.strip():
            raise ValueError("Secret hash cannot be empty or contain leading/trailing whitespace.")

    def __repr__(self) -> str:
        return "SecretHash(******)"

    def __str__(self) -> str:
        return "******"

    def get_hashed_value(self) -> str:
        return self.value

    def matches(self, other: Self | str) -> bool:
        """Сравнивает хеш за постоянное время для защиты от timing-атак."""

        other_value = other.value if isinstance(other, SecretHash) else other
        return hmac.compare_digest(self.value, other_value)
