from functools import lru_cache
from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Application settings loaded from environment variables.

    Sensitive fields (DATABASE_URL, API_KEY_PEPPER, ADMIN_API_KEY,
    STRIPE_SECRET_KEY, STRIPE_WEBHOOK_SECRET) remain strictly server-side
    and must never be exposed to Zivva or client responses.
    """

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    APP_NAME: str = "Zivva Agent-Ready E-commerce API"
    ENVIRONMENT: str = "development"
    DEBUG: bool = True
    API_V1_PREFIX: str = "/api/v1"

    DATABASE_URL: str = "sqlite:///./zivva_ecommerce.db"
    DB_SCHEMA: str = "ecommerce"

    API_KEY_PEPPER: str = "dev-only-change-me-api-key-pepper"
    ADMIN_API_KEY: str = "dev-admin-key-change-me"
    ADMIN_SIGNUP_CODE: str = ""
    CUSTOMER_TOKEN_SECRET: str = "dev-only-change-me-customer-token-secret"
    CUSTOMER_TOKEN_TTL_HOURS: int = 72

    STRIPE_SECRET_KEY: str = ""
    STRIPE_PUBLISHABLE_KEY: str = ""
    STRIPE_WEBHOOK_SECRET: str = ""
    PAYMENT_MODE: str = "auto"  # auto | stripe | simulated

    CORS_ORIGINS: str = "http://localhost:5173,http://127.0.0.1:5173"

    @field_validator("DATABASE_URL", mode="before")
    @classmethod
    def normalize_database_url(cls, value: str) -> str:
        # Render and some PaaS providers issue postgres:// URLs, while SQLAlchemy 2 expects postgresql://
        if isinstance(value, str) and value.startswith("postgres://"):
            return value.replace("postgres://", "postgresql://", 1)
        return value

    @property
    def cors_origins_list(self) -> list[str]:
        return [origin.strip() for origin in self.CORS_ORIGINS.split(",") if origin.strip()]

    @property
    def is_sqlite(self) -> bool:
        return self.DATABASE_URL.startswith("sqlite")


@lru_cache
def get_settings() -> Settings:
    return Settings()
