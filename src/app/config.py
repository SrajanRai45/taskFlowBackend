from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    DATABASE_URL: str = "postgresql+asyncpg://taskflow:taskflow@localhost:5432/taskflow"
    JWT_SECRET: str = "change-me-in-production-at-least-32-bytes"
    CELERY_BROKER_URL: str = "redis://localhost:6379/0"
    CRON_SECRET: str = "change-me-cron-secret"


settings = Settings()
