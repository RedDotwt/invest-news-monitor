"""Economic calendar: queries with plan restrictions, actual-vs-forecast analysis, CSV export."""
import csv
import datetime as dt
import io

from ..cache import TTLCache
from ..models import EconomicEvent, SubscriptionPlan, utcnow
from ..repositories import EconomicEventRepository
from ..schemas import EconomicEventOut, EconomicEventsOut, QueryMeta
from .errors import PermissionDenied
from .metrics import compare_actual

MAX_RANGE_DAYS = 62


def as_utc(value: dt.datetime) -> dt.datetime:
    return value.replace(tzinfo=dt.timezone.utc)


def apply_history_limit(start: dt.datetime, end: dt.datetime, plan: SubscriptionPlan):
    """Business rule: a plan only shows `history_days` of history. Returns (start, end, notes)."""
    notes: list[str] = []
    earliest = utcnow().replace(hour=0, minute=0, second=0, microsecond=0) - dt.timedelta(days=plan.history_days)
    if start < earliest:
        start = earliest
        notes.append(f"The {plan.name} plan shows the last {plan.history_days} days. "
                     f"Choose a larger plan to see older data.")
    if end - start > dt.timedelta(days=MAX_RANGE_DAYS):
        end = start + dt.timedelta(days=MAX_RANGE_DAYS)
        notes.append(f"Ranges are limited to {MAX_RANGE_DAYS} days.")
    return start, end, notes


class CalendarService:
    def __init__(self, events: EconomicEventRepository, cache: TTLCache, ttl: int = 60) -> None:
        self.events = events
        self.cache = cache
        self.ttl = ttl

    # ----- queries ------------------------------------------------------------------------
    def get_events(self, start: dt.datetime, end: dt.datetime, plan: SubscriptionPlan,
                   min_impact: int = 1, countries: list[str] | None = None,
                   q: str | None = None) -> EconomicEventsOut:
        start, end, notes = apply_history_limit(start, end, plan)
        if not plan.all_impacts and min_impact < 2:
            min_impact = 2
            notes.append(f"The {plan.name} plan shows medium and high impact events only.")
        countries = sorted(c.upper() for c in (countries or []))
        key = (f"calendar:{plan.code}:{plan.history_days}:{start:%Y%m%d%H%M}:{end:%Y%m%d%H%M}:"
               f"{min_impact}:{','.join(countries)}:{(q or '').lower()}")

        def load() -> EconomicEventsOut:
            rows = self.events.between(start, end, min_impact, countries, q)
            meta = QueryMeta(plan=plan.code, restricted=bool(notes), notes=notes,
                             date_from=as_utc(start), date_to=as_utc(end))
            return EconomicEventsOut(meta=meta, items=[self._to_dto(r) for r in rows])

        return self.cache.get_or_set(key, load, self.ttl)

    def countries(self) -> list[str]:
        return self.cache.get_or_set("calendar:countries", lambda: list(self.events.countries()), 300)

    def export_csv(self, start: dt.datetime, end: dt.datetime, plan: SubscriptionPlan,
                   min_impact: int = 1, countries: list[str] | None = None, q: str | None = None) -> str:
        if not plan.can_export:
            raise PermissionDenied("CSV export is available on the Pro and Premium plans.")
        data = self.get_events(start, end, plan, min_impact, countries, q)
        out = io.StringIO()
        writer = csv.writer(out)
        writer.writerow(["time_utc", "country", "event", "impact", "actual", "forecast", "previous"])
        for e in data.items:
            writer.writerow([e.time.strftime("%Y-%m-%d %H:%M"), e.country, e.title, e.impact,
                             e.actual or "", e.forecast or "", e.previous or ""])
        return out.getvalue()

    @staticmethod
    def _to_dto(e: EconomicEvent) -> EconomicEventOut:
        direction, sentiment = compare_actual(e.actual, e.forecast, e.previous, e.title)
        return EconomicEventOut(
            id=e.id, time=as_utc(e.event_time), country=e.country, currency=e.currency, title=e.title,
            impact=e.impact, actual=e.actual, forecast=e.forecast, previous=e.previous,
            direction=direction, sentiment=sentiment, source=e.source,
        )
