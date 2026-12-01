from unittest.mock import AsyncMock

import pytest

from ddf.application.outbox import metrics as outbox_metrics
from ddf.application.outbox.config import OutboxConfig
from ddf.application.outbox.metrics import record_backlog
from ddf.application.outbox.processor import OutboxProcessor


@pytest.mark.asyncio
async def test_empty_batch_resets_backlog_snapshot() -> None:
    record_backlog(pending=9, oldest_age_seconds=30.0)

    store = AsyncMock()
    store.acquire.return_value = []
    uow = AsyncMock()

    processor = OutboxProcessor(
        uow=uow,
        outbox_store=store,
        publisher=AsyncMock(),
        config=OutboxConfig(batch_size=10),
    )

    assert await processor.process() == 0
    assert outbox_metrics._pending == 0
    assert outbox_metrics._oldest_age_seconds == 0.0
    uow.commit.assert_awaited_once()
