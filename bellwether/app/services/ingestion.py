"""Synchronisation of REAL external data (news feeds, economic calendar, earnings) into the database.

This is the core business operation that publishes domain events: when new data arrives, or when an
ACTUAL result appears, it publishes events. It does not know who consumes them.
"""
import dataclasses
import datetime as dt
import functools
import logging
import threading
import time
from typing import Callable

from ..events import (
    EarningsSynced, EconomicEventsSynced, EventBus, NewsIngested, ResultPublished,
)
from ..models import EarningsReport, EconomicEvent, NewsArticle, utcnow
from ..providers.base import EarningsItem
from ..repositories import (
    EarningsRepository, EconomicEventRepository, NewsArticleRepository, NewsSourceRepository,
)
from .metrics import derive_tags, surprise_pct

logger = logging.getLogger(__name__)
MAX_ITEMS_PER_FEED = 60

# Only one synchronisation may write at a time (background loop vs. the admin's button).
_SYNC_LOCK = threading.RLock()


def _exclusive(method):
    @functools.wraps(method)
    def wrapper(self, *args, **kwargs):
        with _SYNC_LOCK:
            return method(self, *args, **kwargs)
    return wrapper


@dataclasses.dataclass
class SyncResult:
    kind: str
    created: int = 0
    updated: int = 0
    errors: list[str] = dataclasses.field(default_factory=list)

    def summary(self) -> str:
        text = f"{self.kind}: {self.created} new, {self.updated} updated"
        return text + (f", {len(self.errors)} error(s): " + "; ".join(self.errors[:3]) if self.errors else "")


class IngestionService:
    def __init__(self, sources: NewsSourceRepository, articles: NewsArticleRepository,
                 events: EconomicEventRepository, earnings: EarningsRepository,
                 news_provider, economic_provider, nasdaq_provider, finnhub_provider,
                 bus: EventBus, earnings_days_back: int = 3, earnings_days_ahead: int = 14,
                 earnings_top_n: int = 40, request_delay: float = 0.3,
                 sleep: Callable[[float], None] = time.sleep) -> None:
        self.sources = sources
        self.articles = articles
        self.events = events
        self.earnings = earnings
        self.news_provider = news_provider
        self.economic_provider = economic_provider
        self.nasdaq = nasdaq_provider
        self.finnhub = finnhub_provider
        self.bus = bus
        self.days_back = earnings_days_back
        self.days_ahead = earnings_days_ahead
        self.top_n = earnings_top_n
        self.request_delay = request_delay
        self.sleep = sleep
        self._newly_published: list[EarningsReport] = []

    # ------------------------------------------------------------------ news
    @_exclusive
    def sync_news(self) -> SyncResult:
        result = SyncResult("news")
        ok = failed = 0
        for source in self.sources.active():
            try:
                items = self.news_provider.fetch(source.feed_url)[:MAX_ITEMS_PER_FEED]
                ok += 1
            except Exception as exc:
                failed += 1
                result.errors.append(f"{source.name}: {exc}")
                logger.warning("News feed '%s' failed: %s", source.name, exc)
                continue
            for item in items:
                if self.articles.url_exists(item.url):
                    continue
                tags = derive_tags(item.title, item.summary)
                self.articles.add(NewsArticle(
                    source_id=source.id, title=item.title, summary=item.summary, url=item.url,
                    published_at=item.published_at, tags=",".join(tags),
                ))
                result.created += 1
        self.articles.commit()
        logger.info("News sync finished: %d new articles, %d feeds ok, %d failed", result.created, ok, failed)
        if result.created or failed:
            self.bus.publish(NewsIngested(result.created, ok, failed))
        return result

    # --------------------------------------------------------- economic calendar
    @_exclusive
    def sync_economic(self) -> SyncResult:
        result = SyncResult("economic calendar")
        try:
            items = self.economic_provider.fetch()
        except Exception as exc:
            result.errors.append(str(exc))
            logger.warning("Economic calendar sync failed: %s", exc)
            return result

        published: list[EconomicEvent] = []
        recent_cutoff = utcnow() - dt.timedelta(hours=12)
        for item in items:
            existing = self.events.get_by_key(item.external_key)
            if existing is None:
                event = self.events.add(EconomicEvent(
                    external_key=item.external_key, event_time=item.event_time, country=item.country,
                    currency=item.currency, title=item.title, impact=item.impact, actual=item.actual,
                    forecast=item.forecast, previous=item.previous, source=item.source,
                ))
                result.created += 1
                if item.actual and item.event_time >= recent_cutoff:
                    published.append(event)
                continue
            if existing.is_deleted:  # an administrator removed it: do not bring it back
                continue
            changed = False
            for field in ("forecast", "previous"):
                value = getattr(item, field)
                if value and value != getattr(existing, field):
                    setattr(existing, field, value)
                    changed = True
            if item.impact != existing.impact:
                existing.impact, changed = item.impact, True
            if item.actual and item.actual != existing.actual:
                first_time = existing.actual is None
                existing.actual, changed = item.actual, True
                if first_time:
                    published.append(existing)
            result.updated += int(changed)
        self.events.commit()

        for event in published:
            self.bus.publish(ResultPublished(
                kind="economic", entity_id=event.id, importance=event.impact,
                headline=f"{event.country} {event.title}: {event.actual} (forecast {event.forecast or 'n/a'})",
            ))
        logger.info("Economic sync finished: %d new, %d updated", result.created, result.updated)
        self.bus.publish(EconomicEventsSynced(result.created, result.updated))
        return result

    # ------------------------------------------------------------------ earnings
    @_exclusive
    def sync_earnings(self) -> SyncResult:
        result = SyncResult("earnings")
        today = utcnow().date()
        days = [today + dt.timedelta(days=d) for d in range(-self.days_back, self.days_ahead + 1)]
        days = [d for d in days if d.weekday() < 5]  # no reports on weekends

        # Finnhub (needs a free key) is fetched once: it provides ACTUAL figures and is the fallback
        # list of companies for any day when the Nasdaq calendar cannot be reached.
        finnhub_by_day: dict[dt.date, list[EarningsItem]] = {}
        finnhub_ok = False
        if self.finnhub is not None and days:
            try:
                for item in self.finnhub.fetch_range(days[0], days[-1]):
                    finnhub_by_day.setdefault(item.report_date, []).append(item)
                finnhub_ok = True
            except Exception as exc:
                result.errors.append(f"finnhub: {exc}")
                logger.warning("Finnhub earnings failed: %s", exc)

        nasdaq_down = False
        for day in days:
            items: list[EarningsItem] | None = None
            if not nasdaq_down:
                try:
                    items = self.nasdaq.fetch_day(day)
                    items.sort(key=lambda i: i.market_cap or 0, reverse=True)
                except Exception as exc:
                    if finnhub_ok:
                        # Do not wait for a timeout for every remaining day: Finnhub covers the whole range.
                        nasdaq_down = True
                        logger.warning("Nasdaq earnings calendar is unreachable (%s); using Finnhub for the rest",
                                       exc)
                    else:
                        result.errors.append(f"{day}: {exc}")
                        logger.warning("Nasdaq earnings for %s failed: %s", day, exc)
                        continue
            if items is None:
                fallback = [i for i in finnhub_by_day.get(day, []) if i.revenue_forecast]
                items = sorted(fallback, key=lambda i: i.revenue_forecast or 0, reverse=True)  # may be empty: a holiday
            for item in items[: self.top_n]:
                self._upsert_earnings(item, result)
            if self.request_delay and not nasdaq_down:
                self.sleep(self.request_delay)  # be polite to the public API
        self.earnings.commit()

        for items in finnhub_by_day.values():
            for item in items:
                report = self.earnings.get_by_key(item.external_key)
                if report is None or report.is_deleted:
                    continue
                if self._merge_actuals(report, item):
                    result.updated += 1
        self.earnings.commit()

        for report in self._newly_published:
            self.bus.publish(self._result_event(report))
        self._newly_published = []
        logger.info("Earnings sync finished: %d new, %d updated", result.created, result.updated)
        self.bus.publish(EarningsSynced(result.created, result.updated))
        return result

    def _upsert_earnings(self, item: EarningsItem, result: SyncResult) -> None:
        existing = self.earnings.get_by_key(item.external_key)
        if existing is None:
            self.earnings.add(EarningsReport(
                external_key=item.external_key, report_date=item.report_date, symbol=item.symbol,
                company=item.company, time_of_day=item.time_of_day, fiscal_quarter=item.fiscal_quarter,
                eps_forecast=item.eps_forecast, eps_prev_year=item.eps_prev_year, analysts=item.analysts,
                market_cap=item.market_cap, revenue_forecast=item.revenue_forecast, source=item.source,
            ))
            result.created += 1
            return
        if existing.is_deleted:
            return
        changed = False
        for field in ("company", "time_of_day", "fiscal_quarter", "eps_forecast", "eps_prev_year",
                      "analysts", "market_cap"):
            value = getattr(item, field)
            if value not in (None, "", "unknown") and value != getattr(existing, field):
                setattr(existing, field, value)
                changed = True
        result.updated += int(changed)

    def _merge_actuals(self, report: EarningsReport, item: EarningsItem) -> bool:
        """Copy reported figures from Finnhub; never erase a value with an empty one."""
        changed = False
        had_actual = report.eps_actual is not None
        for field in ("eps_actual", "revenue_actual", "revenue_forecast"):
            value = getattr(item, field)
            if value is not None and value != getattr(report, field):
                setattr(report, field, value)
                changed = True
        if report.eps_forecast is None and item.eps_forecast is not None:
            report.eps_forecast, changed = item.eps_forecast, True
        if changed and not had_actual and report.eps_actual is not None:
            self._newly_published.append(report)
        return changed

    @staticmethod
    def _result_event(report: EarningsReport) -> ResultPublished:
        pct = surprise_pct(report.eps_actual, report.eps_forecast)
        cap = report.market_cap or 0
        importance = 3 if (cap >= 200e9 or (pct is not None and abs(pct) >= 10)) else 2 if cap >= 20e9 else 1
        detail = f" ({pct:+.1f}% vs forecast)" if pct is not None else ""
        return ResultPublished(
            kind="earnings", entity_id=report.id, importance=importance, surprise_pct=pct,
            headline=f"{report.symbol} EPS {report.eps_actual} vs {report.eps_forecast}{detail}",
        )

    # ------------------------------------------------------------------ all
    @_exclusive
    def sync_all(self) -> list[SyncResult]:
        results = []
        for step in (self.sync_economic, self.sync_news, self.sync_earnings):
            try:
                results.append(step())
            except Exception as exc:  # never let one failing step stop the others
                logger.exception("Sync step %s crashed", step.__name__)
                failed = SyncResult(step.__name__)
                failed.errors.append(str(exc))
                results.append(failed)
        return results
