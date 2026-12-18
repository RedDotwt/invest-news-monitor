"""Application settings, read from environment variables or from the .env file in the project folder.

Plain dataclass + python-dotenv (no pydantic-settings): works on Python 3.10 and newer.
"""
import dataclasses
import os
from functools import lru_cache
from pathlib import Path

from dotenv import load_dotenv

ENV_FILE = Path(__file__).resolve().parent.parent / ".env"


@dataclasses.dataclass
class Settings:
    app_name: str = "Bellwether"

    # SQLite works out of the box. For PostgreSQL use e.g.
    # postgresql+psycopg://user:password@localhost:5432/bellwether
    database_url: str = "sqlite:///./bellwether.db"

    secret_key: str = "change-this-secret-in-your-env-file"
    admin_email: str = "admin@bellwether.local"
    admin_password: str = "Admin12345!"

    # Optional free key from https://finnhub.io - adds ACTUAL EPS / revenue to earnings.
    finnhub_api_key: str = ""

    # Background synchronisation of external data
    auto_sync: bool = True
    sync_interval_minutes: int = 30
    earnings_days_back: int = 3
    earnings_days_ahead: int = 14
    earnings_top_n: int = 40  # keep the N biggest companies per day

    http_timeout: float = 15.0
    provider_delay_seconds: float = 0.3  # pause between requests to the public Nasdaq API
    cache_ttl_seconds: int = 60

    log_level: str = "INFO"
    log_dir: str = "logs"


def _cast(kind: type, raw: str):
    if kind is bool:
        return raw.strip().lower() in ("1", "true", "yes", "on")
    return kind(raw.strip())


def load_settings() -> Settings:
    """Environment variables (UPPER_CASE names) override the .env file, which overrides the defaults."""
    load_dotenv(ENV_FILE)
    values = {}
    for field in dataclasses.fields(Settings):
        raw = os.environ.get(field.name.upper())
        if raw is None or raw.strip() == "":
            continue
        values[field.name] = _cast(field.type, raw)
    return Settings(**values)


@lru_cache
def get_settings() -> Settings:
    return load_settings()
