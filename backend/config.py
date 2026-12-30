"""Application configuration loaded securely from environment variables."""

from functools import lru_cache
from pathlib import Path
from pydantic_settings import BaseSettings, SettingsConfigDict


BASE_DIR = Path(__file__).resolve().parent
MODEL_DIR = BASE_DIR / "ml_engine" / "artifacts"
MODEL_DIR.mkdir(parents=True, exist_ok=True)


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=str(BASE_DIR / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_name: str = "TradeMind AI API"
    app_version: str = "1.0.0"
    app_env: str = "development"
    debug: bool = False

    # Database & cache
    database_url: str = f"sqlite:///{BASE_DIR / 'trademind.db'}"
    redis_url: str = ""

    # Security / JWT
    jwt_secret_key: str = "trademind-dev-secret-change-in-production-9f8e7d6c5b4a"
    jwt_algorithm: str = "HS256"
    jwt_expire_minutes: int = 1440
    cors_origins: str = "*"
    rate_limit_per_minute: int = 240

    # Market providers
    binance_base_url: str = "https://data-api.binance.vision"
    binance_api_key: str = ""
    binance_api_secret: str = ""

    twelve_data_api_key: str = ""
    alpaca_api_key: str = ""
    alpaca_secret_key: str = ""
    alpaca_base_url: str = "https://paper-api.alpaca.markets"

    upstox_api_key: str = ""
    upstox_api_secret: str = ""
    upstox_access_token: str = ""

    kite_api_key: str = ""
    kite_access_token: str = ""

    # News & sentiment
    news_api_key: str = ""
    enable_finbert: bool = False

    # AI Analyst LLM
    llm_provider: str = "none"
    gemini_api_key: str = ""
    gemini_model: str = "gemini-2.5-flash"
    openai_api_key: str = ""
    openai_model: str = "gpt-4o-mini"

    # Push notifications
    firebase_credentials_path: str = ""

    @property
    def cors_origin_list(self) -> list[str]:
        if self.cors_origins.strip() == "*":
            return ["*"]
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]

    @property
    def is_postgres(self) -> bool:
        return self.database_url.startswith("postgres")


@lru_cache
def get_settings() -> Settings:
    return Settings()
