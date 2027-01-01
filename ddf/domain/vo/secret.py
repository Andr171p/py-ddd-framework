from dataclasses import dataclass


@dataclass(frozen=True, slots=True, repr=False)
class Secret:
    """Чувствительное значение в открытом виде (сырой пароль, API-ключ или токен).

    Маскирует содержимое при выводе в строку, логах и отладке (``str``, ``repr``),
    предотвращая случайную утечку секрета в tracebacks и журналы событий.
    В отличие от ``SecretHash``, хранит исходное значение до хеширования или
    передачи во внешний сервис и не предназначено для сохранения в БД.
    """

    _value: str

    def get_secret_value(self) -> str:
        return self._value

    def __repr__(self) -> str:
        return "Secret(******)"

    def __str__(self) -> str:
        return "******"
