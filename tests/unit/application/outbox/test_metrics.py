import pytest

from ddf.application.outbox import metrics as outbox_metrics

PENDING = 7
OLDEST_AGE = 12.5


def test_record_backlog_updates_snapshot() -> None:
    outbox_metrics.record_backlog(pending=0, oldest_age_seconds=0.0)
    outbox_metrics.record_backlog(pending=PENDING, oldest_age_seconds=OLDEST_AGE)

    assert outbox_metrics._pending == PENDING
    assert outbox_metrics._oldest_age_seconds == OLDEST_AGE

    observations = outbox_metrics._observe_pending(None)  # type: ignore[arg-type]
    ages = outbox_metrics._observe_oldest_age(None)  # type: ignore[arg-type]

    assert observations[0].value == PENDING
    assert ages[0].value == OLDEST_AGE


def test_record_backlog_rejects_negatives() -> None:
    with pytest.raises(ValueError):
        outbox_metrics.record_backlog(pending=-1)

    with pytest.raises(ValueError):
        outbox_metrics.record_backlog(oldest_age_seconds=-0.1)
