"""
Trading Noobs Backend - Configuration
"""
from pydantic_settings import BaseSettings
from functools import lru_cache
from typing import Optional


DEFAULT_DEVELOPMENT_SECRET_KEY = "your-super-secret-key-change-in-production"


class Settings(BaseSettings):
    # Database
    # In production, use "postgresql://user:pass@db_host:5432/db_name"
    database_url: str = "sqlite:///./tradingnoobs.db"
    
    # Security
    secret_key: str = DEFAULT_DEVELOPMENT_SECRET_KEY
    algorithm: str = "HS256"
    access_token_expire_minutes: int = 43200  # Default 30 days for better experience
    
    # CORS
    cors_origins: str = "http://localhost:3000,http://localhost"
    
    # File Upload
    upload_dir: str = "./uploads"
    max_upload_size: int = 10 * 1024 * 1024  # 10MB
    
    # Environment
    env_name: str = "development"  # development / production
    auto_create_schema: Optional[bool] = None
    release_profile: str = "JOURNAL_BASELINE"

    class Config:
        env_file = ".env"
        env_file_encoding = "utf-8"
        case_sensitive = False
        extra = "ignore"


class _OptionalCapabilitySettings(BaseSettings):
    """Environment-backed settings loaded only by one optional capability."""

    class Config:
        env_file = ".env"
        env_file_encoding = "utf-8"
        case_sensitive = False
        extra = "ignore"


class AIProviderSettings(_OptionalCapabilitySettings):
    llm_api_url: str = "https://api.openai.com/v1"
    llm_api_key: Optional[str] = None
    llm_model: str = "gpt-4-turbo"


class MarketProviderSettings(_OptionalCapabilitySettings):
    finnhub_api_key: Optional[str] = None


class BrokerProviderSettings(_OptionalCapabilitySettings):
    binance_api_key: Optional[str] = None
    binance_api_secret: Optional[str] = None


class FinhubFeedSettings(_OptionalCapabilitySettings):
    """Read-only Finhub research feed settings loaded strictly from managed env."""

    finhub_feed_base_url: Optional[str] = None
    finhub_feed_local_dir: Optional[str] = None
    finhub_archive_base_url: str = "https://finhub.101465.xyz"
    finhub_access_client_id: Optional[str] = None
    finhub_access_client_secret: Optional[str] = None
    finhub_feed_cache_ttl_seconds: int = 120
    finhub_feed_timeout_seconds: float = 8.0


@lru_cache()
def get_settings() -> Settings:
    return Settings()


@lru_cache()
def get_ai_provider_settings() -> AIProviderSettings:
    return AIProviderSettings()


@lru_cache()
def get_market_provider_settings() -> MarketProviderSettings:
    return MarketProviderSettings()


@lru_cache()
def get_broker_provider_settings() -> BrokerProviderSettings:
    return BrokerProviderSettings()


@lru_cache()
def get_finhub_feed_settings() -> FinhubFeedSettings:
    return FinhubFeedSettings()


def validate_release_settings(settings: Settings) -> None:
    if settings.env_name.strip().lower() != "production":
        return
    secret_key = settings.secret_key.strip()
    if (
        len(secret_key) < 32
        or secret_key == DEFAULT_DEVELOPMENT_SECRET_KEY
        or len(set(secret_key)) < 8
    ):
        raise RuntimeError(
            "Production SECRET_KEY must be a non-default, high-entropy value of at least 32 characters"
        )
