"""Finnhub earnings calendar (free API key): ACTUAL EPS and revenue + estimates.

Used to enrich the Nasdaq calendar with the real reported figures after a company reports.
"""
import datetime as dt

import httpx

from .base import EarningsItem

URL = "https://finnhub.io/api/v1/calendar/earnings"
_HOUR_MAP = {"bmo": "bmo", "amc": "amc"}


def parse_payload(payload: dict) -> list[EarningsItem]:
    items: list[EarningsItem] = []
    for row in (payload or {}).get("earningsCalendar") or []:
        symbol = (row.get("symbol") or "").strip().upper()
        try:
            day = dt.date.fromisoformat(row.get("date") or "")
        except ValueError:
            continue
        if not symbol:
            continue
        quarter, year = row.get("quarter"), row.get("year")
        items.append(
            EarningsItem(
                symbol=symbol,
                report_date=day,
                time_of_day=_HOUR_MAP.get(row.get("hour") or "", "unknown"),
                fiscal_quarter=f"Q{quarter} {year}" if quarter and year else None,
                eps_forecast=row.get("epsEstimate"),
                eps_actual=row.get("epsActual"),
                revenue_forecast=row.get("revenueEstimate"),
                revenue_actual=row.get("revenueActual"),
                source="finnhub",
            )
        )
    return items


class FinnhubEarningsProvider:
    def __init__(self, client: httpx.Client, api_key: str) -> None:
        self.client = client
        self.api_key = api_key

    def fetch_range(self, start: dt.date, end: dt.date) -> list[EarningsItem]:
        response = self.client.get(
            URL, params={"from": start.isoformat(), "to": end.isoformat(), "token": self.api_key}
        )
        response.raise_for_status()
        return parse_payload(response.json())
