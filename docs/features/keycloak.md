# Приём токенов Keycloak

Экспериментальная интеграция `ddf.infra.integrations.keycloak` рассчитана на API, которое получает уже выпущенный токен доступа Keycloak. Для перенаправления на вход, обмена кода и управления сессиями потребуется отдельный клиент.

## Одна конфигурация на доверенный источник

```python
from ddf.infra.integrations.keycloak import (
    KeycloakConfig,
    KeycloakTokenVerifier,
    VerifiedToken,
)


async def verify_access(verifier: KeycloakTokenVerifier, raw_token: str) -> VerifiedToken:
    return await verifier.verify(raw_token)


config = KeycloakConfig(
    issuer_url="https://login.example.org/realms/staff",
    audience="media-api",
)
verifier = KeycloakTokenVerifier(config)
```

Создайте проверяющий объект при запуске API. Передайте в `verify` строку токена без префикса `Bearer `. При завершении вызовите `await verifier.close()`. Для клиента ключей требуется `aiohttp`, для RSA — `cryptography`. Проверьте их наличие в зависимостях сервиса.

Издатель и аудитория задаются конфигурацией сервиса. В приведённом примере API принимает токен для `media-api`. Адрес источника ключей нельзя брать из запроса пользователя. Проверки издателя и получателя описаны в [RFC 8725, разделы 3.8 и 3.9](https://www.rfc-editor.org/rfc/rfc8725.html#section-3.8).

## Что делать с результатом

| Результат | Решение обработчика |
|---|---|
| `VerifiedToken` | Прочитать `issuer`, `subject`, `audience` и `claims`. Отдельно проверить право на запрошенный объект |
| `InvalidTokenError` | Отклонить токен. Проверить настройки `aud`, `iss`, срок и формат токена без вывода самого токена в журнал |
| `KeycloakUnavailableError` | Сообщить о недоступности зависимости. Повторный вход пользователя сам по себе сбой сети не исправит |

В текущем профиле обязательны `exp`, `iat`, `iss`, `aud` и `sub`. Проверяется также значение `typ` в **теле** токена, по умолчанию `Bearer`. Это важно при подключении другого поставщика OIDC. Совпадения алгоритма подписи недостаточно для совместимости.

`KeycloakConfig` читает переменные с префиксом `KEYCLOAK_`. По умолчанию разрешён `RS256`, срок кэширования открытых ключей составляет 300 секунд, пауза между принудительными обновлениями — 5 секунд. При смене ключей проверьте, что процесс может получить новый набор ключей по сети.
