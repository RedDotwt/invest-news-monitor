"""Decoupled communication through domain events (the 'bonus' requirement).

Business operations in the Services layer publish events to the EventBus. They do not know who
listens. Independent consumers (see consumers.py) subscribe and react on their own.
"""
import dataclasses
import logging
from collections import defaultdict
from typing import Callable

logger = logging.getLogger(__name__)


@dataclasses.dataclass(frozen=True)
class DomainEvent:
    @property
    def name(self) -> str:
        return type(self).__name__

    def describe(self) -> str:
        return self.name


@dataclasses.dataclass(frozen=True)
class NewsIngested(DomainEvent):
    new_articles: int
    sources_ok: int
    sources_failed: int

    def describe(self) -> str:
        return (f"{self.new_articles} new articles from {self.sources_ok} sources"
                f" ({self.sources_failed} failed)")


@dataclasses.dataclass(frozen=True)
class EconomicEventsSynced(DomainEvent):
    created: int
    updated: int

    def describe(self) -> str:
        return f"Economic calendar synced: {self.created} new, {self.updated} updated"


@dataclasses.dataclass(frozen=True)
class EarningsSynced(DomainEvent):
    created: int
    updated: int

    def describe(self) -> str:
        return f"Earnings calendar synced: {self.created} new, {self.updated} updated"


@dataclasses.dataclass(frozen=True)
class ResultPublished(DomainEvent):
    """An ACTUAL figure appeared for an economic event or an earnings report."""
    kind: str  # "economic" | "earnings"
    entity_id: int
    headline: str
    importance: int  # 1..3
    surprise_pct: float | None = None

    def describe(self) -> str:
        return f"Result published: {self.headline}"


@dataclasses.dataclass(frozen=True)
class EntityChanged(DomainEvent):
    """An administrator created / updated / deleted / restored a record."""
    entity: str
    entity_id: int
    action: str

    def describe(self) -> str:
        return f"Admin {self.action}: {self.entity} #{self.entity_id}"


Handler = Callable[[DomainEvent], None]


class EventBus:
    def __init__(self) -> None:
        self._handlers: dict[type, list[Handler]] = defaultdict(list)

    def subscribe(self, event_type: type, handler: Handler) -> None:
        self._handlers[event_type].append(handler)

    def publish(self, event: DomainEvent) -> None:
        logger.info("Event published: %s", event.describe())
        for event_type, handlers in list(self._handlers.items()):
            if isinstance(event, event_type):
                for handler in handlers:
                    try:
                        handler(event)
                    except Exception:  # a failing consumer must never break the publisher
                        logger.exception("Consumer %s failed for %s", handler, event.name)
