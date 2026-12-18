"""Earnings calendar from Nasdaq's public JSON endpoint (no API key needed).

Provides: company, report date, before/after market, EPS forecast, analysts count,
last year's EPS, market cap, fiscal quarter.
"""
import datetime as dt
import re

import httpx

from .base import EarningsItem

URL = "https://api.nasdaq.com/api/calendar/earnings"
_HEADERS = {
    "Accept": "application/json, text/plain, */*",
    "Origin": "https://www.nasdaq.com",
    "Referer": "https://www.nasdaq.com/market-activity/earnings",
}
_TIME_MAP = {"time-pre-market": "bmo", "time-after-hours": "amc"}


def parse_money(value) -> float | None:
    """'$1.23' -> 1.23, '($0.11)' -> -0.11, '$60,346,146,595' -> 60346146595.0, 'N/A' -> None."""
    if value is None:
        return None
    text = str(value).strip()
    if not text or text.upper() in {"N/A", "NA", "--", "-"}:
        return None
    negative = text.startswith("(") and text.endswith(")") or text.startswith("-")
    digits = re.sub(r"[^0-9.]", "", text)
    if not digits or digits == ".":
        return None
    number = float(digits)
    return -number if negative else number


def parse_rows(payload: dict, day: dt.date) -> list[EarningsItem]:
    rows = ((payload or {}).get("data") or {}).get("rows") or []
    items: list[EarningsItem] = []
    for row in rows:
        symbol = (row.get("symbol") or "").strip().upper()
        if not symbol:
            continue
        analysts = row.get("noOfEsts")
        items.append(
            EarningsItem(
                symbol=symbol,
                report_date=day,
                company=(row.get("name") or "").strip(),
                time_of_day=_TIME_MAP.get(row.get("time") or "", "unknown"),
                fiscal_quarter=(row.get("fiscalQuarterEnding") or None),
                eps_forecast=parse_money(row.get("epsForecast")),
                eps_prev_year=parse_money(row.get("lastYearEPS")),
                analysts=int(analysts) if str(analysts).isdigit() else None,
                market_cap=parse_money(row.get("marketCap")),
                source="nasdaq",
            )
        )
    return items


class NasdaqEarningsProvider:
    def __init__(self, client: httpx.Client) -> None:
        self.client = client

    def fetch_day(self, day: dt.date) -> list[EarningsItem]:
        response = self.client.get(URL, params={"date": day.isoformat()}, headers=_HEADERS)
        response.raise_for_status()
        return parse_rows(response.json(), day)
