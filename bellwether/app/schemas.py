"""Pydantic DTOs: the JSON contract of the user-facing API (visible in /docs)."""
import datetime as dt

from pydantic import BaseModel, ConfigDict


class PlanOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    code: str
    name: str
    price_eur: float
    history_days: int
    all_impacts: bool
    can_export: bool
    has_alerts: bool
    description: str


class UserOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    email: str
    full_name: str
    is_admin: bool
    plan: PlanOut


class MeOut(BaseModel):
    authenticated: bool
    user: UserOut | None = None
    plan: PlanOut
    csrf_token: str


class SubscribeIn(BaseModel):
    plan_code: str


class QueryMeta(BaseModel):
    plan: str
    restricted: bool
    notes: list[str]
    date_from: dt.datetime | dt.date
    date_to: dt.datetime | dt.date


class EconomicEventOut(BaseModel):
    id: int
    time: dt.datetime
    country: str
    currency: str
    title: str
    impact: int
    actual: str | None
    forecast: str | None
    previous: str | None
    direction: str | None      # above / below / inline  (actual vs forecast)
    sentiment: str | None      # good / bad / neutral
    source: str


class EconomicEventsOut(BaseModel):
    meta: QueryMeta
    items: list[EconomicEventOut]


class EarningsOut(BaseModel):
    id: int
    date: dt.date
    symbol: str
    company: str
    time_of_day: str
    fiscal_quarter: str | None
    eps_forecast: float | None
    eps_actual: float | None
    eps_prev_year: float | None
    eps_surprise_pct: float | None
    revenue_forecast: float | None
    revenue_actual: float | None
    revenue_surprise_pct: float | None
    result: str | None         # beat / miss / inline
    market_cap: float | None
    analysts: int | None
    source: str


class EarningsListOut(BaseModel):
    meta: QueryMeta
    items: list[EarningsOut]


class NewsOut(BaseModel):
    id: int
    title: str
    summary: str
    url: str
    source: str
    published_at: dt.datetime
    tags: list[str]


class NewsPageOut(BaseModel):
    total: int
    page: int
    page_size: int
    items: list[NewsOut]


class TagCount(BaseModel):
    tag: str
    count: int


class AlertOut(BaseModel):
    id: int
    created_at: dt.datetime
    kind: str
    importance: int
    message: str


class AlertsOut(BaseModel):
    locked: bool
    items: list[AlertOut]
