from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    APP_NAME: str = "Payment Service"
    DEBUG: bool = False
    LOG_LEVEL: str = "INFO"

    DATABASE_URL: str = "sqlite+aiosqlite:///./data/payments.db"

    PROVIDER_URL: str = "http://provider-simulator:8081"
    PROVIDER_TIMEOUT: int = 30
    MAX_RETRIES: int = 5
    RETRY_BASE_DELAY: float = 0.5

    class Config:
        env_file = ".env"
        env_file_encoding = "utf-8"


settings = Settings()
