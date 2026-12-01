import builtins

import pytest

from ddf.infra.observability.config import ObservabilityConfig
from ddf.infra.observability.setup import configure_observability


def test_configure_observability_disabled_returns_none() -> None:
    assert configure_observability(ObservabilityConfig(enabled=False)) is None


def test_configure_observability_requires_sdk_when_enabled(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("OTEL_SDK_DISABLED", raising=False)

    real_import = builtins.__import__

    def _block_sdk(name: str, *args: object, **kwargs: object):
        if name.startswith(("opentelemetry.sdk", "opentelemetry.exporter")):
            raise ImportError(name)
        return real_import(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", _block_sdk)

    with pytest.raises(RuntimeError, match="observability"):
        configure_observability(ObservabilityConfig(enabled=True))
