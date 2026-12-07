from __future__ import annotations

from decimal import Decimal
from functools import lru_cache
from typing import Literal

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    APP_NAME: str = "Kestrel Financial Forensics API"
    API_V1_PREFIX: str = "/api/v1"
    DEBUG: bool = False

    # Persistence & Cache
    DATABASE_URL: str = "sqlite+aiosqlite:///./kestrel.db"
    REDIS_URL: str = ""

    # CORS
    CORS_ORIGINS: list[str] = [
        "http://localhost:3000",
        "http://127.0.0.1:3000",
    ]

    # LLM Integration (Zero-Key Local Mode supported when unset)
    LLM_PROVIDER: Literal["auto", "anthropic", "gemini", "none"] = "auto"
    ANTHROPIC_API_KEY: str = ""
    ANTHROPIC_MODEL: str = "claude-3-5-sonnet-latest"
    GEMINI_API_KEY: str = ""
    GEMINI_MODEL: str = "gemini-2.0-flash"
    LLM_TIMEOUT_SECONDS: float = 12.0

    # Entity Resolution
    FUZZY_MATCH_THRESHOLD: int = 86
    LLM_BATCH_SIZE: int = 20

    # Bounded Temporal Circular-Trading Detector
    CIRCULAR_MIN_HOPS: int = 2
    CIRCULAR_MAX_HOPS: int = 4
    CIRCULAR_MAX_WINDOW_HOURS: int = 72
    CIRCULAR_MIN_AMOUNT_RATIO: Decimal = Decimal("0.85")
    CIRCULAR_MAX_AMOUNT_RATIO: Decimal = Decimal("1.02")
    CIRCULAR_MIN_MATERIALITY_INR: Decimal = Decimal("50000.00")
    CIRCULAR_MIN_MATERIALITY_USD: Decimal = Decimal("1000.00")

    # Invoice Reconciliation
    RECON_DATE_MIN_DAYS: int = -3
    RECON_DATE_MAX_DAYS: int = 30

    # Behavioral Signals
    BALANCE_TOLERANCE: Decimal = Decimal("0.01")
    CASH_STUFFING_MULTIPLIER: Decimal = Decimal("2.5")
    ROUND_NUMBER_RATIO_THRESHOLD: Decimal = Decimal("0.45")


@lru_cache
def get_settings() -> Settings:
    return Settings()
