import pytest
import structlog
from structlog.contextvars import clear_contextvars

from tests.helpers.logging import configure_structlog_for_tests


@pytest.fixture(autouse=True)
def _structlog_test_config() -> None:
    configure_structlog_for_tests()
    yield
    clear_contextvars()
    structlog.reset_defaults()
