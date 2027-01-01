from typing import Self

from datetime import timedelta

from pydantic import Field, PositiveInt, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class SingleFlightConfig(BaseSettings):
    """Конфигурация ограничения распределённого выполнения."""

    model_config = SettingsConfigDict(env_prefix="SINGLEFLIGHT_", frozen=True)

    lease_ttl: timedelta = Field(default=timedelta(seconds=15), gt=timedelta())
    renew_interval: timedelta = Field(default=timedelta(seconds=5), gt=timedelta())

    operation_timeout: timedelta = Field(default=timedelta(seconds=30), gt=timedelta())
    wait_timeout: timedelta = Field(default=timedelta(seconds=35), gt=timedelta())

    result_ttl: timedelta = Field(default=timedelta(seconds=15), gt=timedelta())

    max_result_size: PositiveInt = Field(default=1024 * 1024)

    @model_validator(mode="after")
    def validate_config(self) -> Self:
        if self.renew_interval >= self.lease_ttl:
            raise ValueError("renew_interval must be less than lease_ttl")

        return self
