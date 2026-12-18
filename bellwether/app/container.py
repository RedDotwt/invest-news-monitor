"""Composition root: builds the long-lived objects once and hands them out through dependency injection."""
import dataclasses
from typing import Any

from sqlalchemy.engine import Engine
from sqlalchemy.orm import sessionmaker

from .cache import TTLCache
from .config import Settings
from .consumers import register_consumers
from .database import Base, make_engine, make_session_factory
from .events import EventBus
from .providers.base import ResilientClient
from .providers.faireconomy import EconomicCalendarProvider
from .providers.finnhub import FinnhubEarningsProvider
from .providers.nasdaq import NasdaqEarningsProvider
from .providers.rss import RssNewsProvider
from . import models  # noqa: F401  (registers the tables on Base.metadata)


@dataclasses.dataclass
class Container:
    settings: Settings
    engine: Engine
    session_factory: sessionmaker
    cache: TTLCache
    bus: EventBus
    news_provider: Any
    economic_provider: Any
    nasdaq_provider: Any
    finnhub_provider: Any  # None when no API key is configured

    def create_schema(self) -> None:
        Base.metadata.create_all(self.engine)


def build_container(settings: Settings, **overrides) -> Container:
    """`overrides` lets tests inject fake providers or another engine."""
    engine = overrides.get("engine") or make_engine(settings.database_url)
    session_factory = make_session_factory(engine)
    cache = TTLCache(default_ttl=settings.cache_ttl_seconds)
    bus = EventBus()
    register_consumers(bus, session_factory, cache)

    client = ResilientClient(settings.http_timeout)
    finnhub = FinnhubEarningsProvider(client, settings.finnhub_api_key) if settings.finnhub_api_key else None
    return Container(
        settings=settings, engine=engine, session_factory=session_factory, cache=cache, bus=bus,
        news_provider=overrides.get("news_provider") or RssNewsProvider(client),
        economic_provider=overrides.get("economic_provider") or EconomicCalendarProvider(client),
        nasdaq_provider=overrides.get("nasdaq_provider") or NasdaqEarningsProvider(client),
        finnhub_provider=overrides["finnhub_provider"] if "finnhub_provider" in overrides else finnhub,
    )
