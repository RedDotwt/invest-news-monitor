"""Independent consumers of domain events. None of them knows about the others or about the publisher.

1. ActivityLogConsumer      - writes every event to the activity_log table (audit trail)
2. CacheInvalidationConsumer - removes stale entries from the cache
3. AlertConsumer            - turns notable results into alerts for Premium subscribers
"""
import logging

from .cache import TTLCache
from .events import (
    DomainEvent, EarningsSynced, EconomicEventsSynced, EntityChanged, EventBus, NewsIngested,
    ResultPublished,
)
from .models import ActivityLog, Alert

logger = logging.getLogger(__name__)


class ActivityLogConsumer:
    def __init__(self, session_factory) -> None:
        self.session_factory = session_factory

    def __call__(self, event: DomainEvent) -> None:
        with self.session_factory() as db:
            db.add(ActivityLog(event_type=event.name, message=event.describe()[:500]))
            db.commit()


class CacheInvalidationConsumer:
    _ENTITY_PREFIXES = {
        "news_sources": ("news:",),
        "news_articles": ("news:",),
        "economic_events": ("calendar:",),
        "earnings_reports": ("earnings:",),
        "subscription_plans": ("calendar:", "earnings:"),
        "user_plan": (),
    }

    def __init__(self, cache: TTLCache) -> None:
        self.cache = cache

    def __call__(self, event: DomainEvent) -> None:
        prefixes: tuple[str, ...] = ()
        if isinstance(event, NewsIngested):
            prefixes = ("news:",)
        elif isinstance(event, EconomicEventsSynced):
            prefixes = ("calendar:",)
        elif isinstance(event, EarningsSynced):
            prefixes = ("earnings:",)
        elif isinstance(event, ResultPublished):
            prefixes = ("calendar:", "earnings:")
        elif isinstance(event, EntityChanged):
            prefixes = self._ENTITY_PREFIXES.get(event.entity, ())
        for prefix in prefixes:
            self.cache.invalidate_prefix(prefix)


class AlertConsumer:
    BIG_SURPRISE_PCT = 10.0

    def __init__(self, session_factory) -> None:
        self.session_factory = session_factory

    def __call__(self, event: ResultPublished) -> None:
        big_surprise = event.surprise_pct is not None and abs(event.surprise_pct) >= self.BIG_SURPRISE_PCT
        if event.importance < 3 and not big_surprise:
            return
        with self.session_factory() as db:
            db.add(Alert(kind=event.kind, importance=event.importance, message=event.headline[:500]))
            db.commit()
        logger.info("Alert created: %s", event.headline)


def register_consumers(bus: EventBus, session_factory, cache: TTLCache) -> None:
    bus.subscribe(DomainEvent, ActivityLogConsumer(session_factory))
    bus.subscribe(DomainEvent, CacheInvalidationConsumer(cache))
    bus.subscribe(ResultPublished, AlertConsumer(session_factory))
