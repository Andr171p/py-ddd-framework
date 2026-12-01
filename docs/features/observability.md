# Observability

DDF следует OpenTelemetry-first модели: каркас пишет телеметрию через **API**, а SDK, экспортёры и auto-instrumentation подключаются optional extra.

## Установка

Базовый пакет зависит только от `opentelemetry-api`. Метрики и `trace_id` в логах работают даже без SDK (instruments / spans становятся no-op).

```shell
# экспорт OTLP + FastAPI instrumentation
uv sync --extra observability
```

В приложении:

```python
from ddf.api.observability import ObservabilityConfig, configure_observability, instrument_fastapi

runtime = configure_observability(ObservabilityConfig(enabled=True))
instrument_fastapi(app, runtime=runtime)
```

Нужны `OTEL_SERVICE_NAME` и endpoint экспортёра (`OTEL_EXPORTER_OTLP_*`). `OBSERVABILITY_ENABLED=false` или `OTEL_SDK_DISABLED=true` оставляют процесс без providers.

## Как устроены метрики

Instruments создаются один раз на уровне Python-модуля рядом с подсистемой (`application/*/metrics.py`, `ratelimit/metrics.py`) и вызываются в hot path. Отдельные wrapper-классы вроде `RealtimeMetrics` не нужны — это рекомендуемый подход OpenTelemetry.

Для outbox gauges `events.pending` и `oldest_event.age` callback читает **process-local snapshot**. Worker / processor обновляет его через `record_backlog()`; SQL/Mongo в callback не выполняется.

```python
from ddf.application.outbox.metrics import record_backlog

# опциональная diagnostic-операция в своём цикле
record_backlog(pending=42, oldest_age_seconds=3.5)
```

Пустой batch в `OutboxProcessor` сбрасывает snapshot в `pending=0`, `oldest_age=0`. Ненулевой batch обновляет age по `min(occurred_on)` захваченных сообщений; полный размер backlog задавайте сами через `record_backlog(pending=...)`.

## Каталог метрик

Префикс имени: `ddf.<module>.…`.

| Модуль | Метрика | Тип |
| --- | --- | --- |
| Realtime | `connections.active` | UpDownCounter |
| Realtime | `connections.accepted` | Counter |
| Realtime | `connections.rejected` | Counter (`reason`) |
| Realtime | `connections.closed` | Counter |
| Realtime | `connection.duration` | Histogram |
| Realtime | `messages.sent` | Counter |
| Realtime | `messages.received` | Counter |
| Realtime | `queue.overflows` | Counter (`policy`) |
| Outbox | `events.published` | Counter |
| Outbox | `publish.failures` | Counter |
| Outbox | `publish.retries` | Counter |
| Outbox | `events.pending` | ObservableGauge |
| Outbox | `oldest_event.age` | ObservableGauge |
| Outbox | `batch.size` | Histogram |
| Outbox | `batch.duration` | Histogram |
| Rate Limit | `decisions` | Counter (`algorithm`, `outcome`) |
| Rate Limit | `decision.duration` | Histogram (`algorithm`) |

Планируются постепенно: Storage, Repository, UoW, Messaging — в том же стиле colocated instruments.

### Атрибуты

- `connections.rejected.reason`: `rate_limit` \| `connection_limit` \| `unavailable`
- `queue.overflows.policy`: `disconnect` \| `drop_oldest` \| `block`
- `rate_limit.decisions.outcome`: `allowed` \| `rejected`
- `rate_limit.*.algorithm`: `token_bucket` \| `sliding_window` \| `fixed_window`

## Слои

| Слой | Ответственность |
| --- | --- |
| `ddf.infra.observability` | config / `configure_observability` / runtime |
| `ddf.api.observability` | FastAPI instrumentation |
| colocated `metrics.py` | доменные / инфраструктурные counters рядом с кодом |

Core DDF никогда не импортирует `opentelemetry.sdk` на import-path публичных модулей: SDK подтягивается лениво внутри `configure_observability` / `instrument_fastapi`.
