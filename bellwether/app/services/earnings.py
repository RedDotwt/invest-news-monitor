"""Earnings reports: EPS / revenue surprise (beat, miss, in line) and plan restrictions."""
import datetime as dt

from ..cache import TTLCache
from ..models import EarningsReport, SubscriptionPlan, utcnow
from ..repositories import EarningsRepository
from ..schemas import EarningsListOut, EarningsOut, QueryMeta
from .calendar import MAX_RANGE_DAYS
from .metrics import earnings_result, surprise_pct


class EarningsService:
    def __init__(self, earnings: EarningsRepository, cache: TTLCache, ttl: int = 60) -> None:
        self.earnings = earnings
        self.cache = cache
        self.ttl = ttl

    def get_reports(self, start: dt.date, end: dt.date, plan: SubscriptionPlan,
                    q: str | None = None, result: str | None = None) -> EarningsListOut:
        notes: list[str] = []
        earliest = utcnow().date() - dt.timedelta(days=plan.history_days)
        if start < earliest:
            start = earliest
            notes.append(f"The {plan.name} plan shows the last {plan.history_days} days. "
                         f"Choose a larger plan to see older data.")
        if (end - start).days > MAX_RANGE_DAYS:
            end = start + dt.timedelta(days=MAX_RANGE_DAYS)
            notes.append(f"Ranges are limited to {MAX_RANGE_DAYS} days.")
        key = f"earnings:{plan.code}:{plan.history_days}:{start}:{end}:{(q or '').lower()}:{result or ''}"

        def load() -> EarningsListOut:
            items = [self.to_dto(r) for r in self.earnings.between(start, end, q)]
            if result:
                items = [i for i in items if i.result == result]
            meta = QueryMeta(plan=plan.code, restricted=bool(notes), notes=notes, date_from=start, date_to=end)
            return EarningsListOut(meta=meta, items=items)

        return self.cache.get_or_set(key, load, self.ttl)

    @staticmethod
    def to_dto(r: EarningsReport) -> EarningsOut:
        eps_pct = surprise_pct(r.eps_actual, r.eps_forecast)
        rev_pct = surprise_pct(r.revenue_actual, r.revenue_forecast)
        return EarningsOut(
            id=r.id, date=r.report_date, symbol=r.symbol, company=r.company, time_of_day=r.time_of_day,
            fiscal_quarter=r.fiscal_quarter, eps_forecast=r.eps_forecast, eps_actual=r.eps_actual,
            eps_prev_year=r.eps_prev_year, eps_surprise_pct=eps_pct, revenue_forecast=r.revenue_forecast,
            revenue_actual=r.revenue_actual, revenue_surprise_pct=rev_pct, result=earnings_result(eps_pct),
            market_cap=r.market_cap, analysts=r.analysts, source=r.source,
        )
