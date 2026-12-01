from pydantic_settings import BaseSettings, SettingsConfigDict


class ObservabilityConfig(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="OBSERVABILITY_")

    enabled: bool = False
