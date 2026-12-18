"""Economic calendar (macro releases) from the public weekly JSON feed used by Forex Factory.

The feed lists: time, currency/country, event, impact, forecast, previous.
It does not always carry the ACTUAL value - administrators can enter it in the admin panel,
and a value delivered by the feed (when present) always wins.
"""
import datetime as dt
import time

import httpx

from .base import EconomicItem

URLS = [
    "https://nfs.faireconomy.media/ff_calendar_thisweek.json",
    "https://nfs.faireconomy.media/ff_calendar_nextweek.json",
]
CURRENCY_TO_COUNTRY = {
    "USD": "US", "EUR": "EU", "GBP": "GB", "JPY": "JP", "AUD": "AU", "CAD": "CA",
    "CHF": "CH", "NZD": "NZ", "CNY": "CN", "ALL": "WW",
}
IMPACT = {"high": 3, "medium": 2, "low": 1, "holiday": 1, "non-economic": 1}


def _clean(value) -> str | None:
    text = str(value).strip() if value is not None else ""
    return text or None


def parse_events(payload: list) -> list[EconomicItem]:
    items: list[EconomicItem] = []
    for row in payload or []:
        try:
            when = dt.datetime.fromisoformat(str(row["date"]).replace("Z", "+00:00"))
        except (KeyError, ValueError):
            continue
        if when.tzinfo is not None:
            when = when.astimezone(dt.timezone.utc).replace(tzinfo=None)
        title = _clean(row.get("title"))
        if not title:
            continue
        currency = (_clean(row.get("country")) or "").upper()
        items.append(
            EconomicItem(
                event_time=when,
                country=CURRENCY_TO_COUNTRY.get(currency, currency[:2] or "WW"),
                currency=currency[:3],
                title=title[:300],
                impact=IMPACT.get(str(row.get("impact", "")).lower(), 1),
                actual=_clean(row.get("actual")),
                forecast=_clean(row.get("forecast")),
                previous=_clean(row.get("previous")),
                source="faireconomy",
            )
        )
    return items


class RateLimited(Exception):
    """The feed answered 429: it only allows a few requests per period."""


class EconomicCalendarProvider:
    MIN_INTERVAL = 15 * 60  # the feed is rate limited; the data changes slowly, so do not ask more often

    def __init__(self, client: httpx.Client, urls: list[str] | None = None, clock=time.monotonic) -> None:
        self.client = client
        self.urls = urls or URLS
        self.clock = clock
        self._cached: tuple[float, list[EconomicItem]] | None = None

    def fetch(self) -> list[EconomicItem]:
        if self._cached and self.clock() - self._cached[0] < self.MIN_INTERVAL:
            return list(self._cached[1])
        items: list[EconomicItem] = []
        errors: list[Exception] = []
        for url in self.urls:
            try:
                response = self.client.get(url)
                if response.status_code == 429:
                    raise RateLimited("economic calendar feed is rate limited (HTTP 429); "
                                      "the saved events are kept, try again in a few minutes")
                response.raise_for_status()
                items.extend(parse_events(response.json()))
            except Exception as exc:  # one missing week must not hide the other
                errors.append(exc)
        if items:
            self._cached = (self.clock(), items)
        elif errors:
            raise errors[0]
        return items
