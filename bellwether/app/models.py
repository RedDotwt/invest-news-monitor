"""ORM entities (Code First). All business entities support soft delete via deleted_at."""
import datetime as dt
from typing import Optional

from sqlalchemy import (
    Boolean, Date, DateTime, Float, ForeignKey, Integer, String, Text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .database import Base


def utcnow() -> dt.datetime:
    """Naive UTC timestamp (all datetimes are stored as UTC)."""
    return dt.datetime.now(dt.timezone.utc).replace(tzinfo=None)


class SoftDeleteMixin:
    deleted_at: Mapped[Optional[dt.datetime]] = mapped_column(DateTime, nullable=True, index=True)

    @property
    def is_deleted(self) -> bool:
        return self.deleted_at is not None


class SubscriptionPlan(SoftDeleteMixin, Base):
    __tablename__ = "subscription_plans"

    id: Mapped[int] = mapped_column(primary_key=True)
    code: Mapped[str] = mapped_column(String(20), unique=True)
    name: Mapped[str] = mapped_column(String(60))
    price_eur: Mapped[float] = mapped_column(Float, default=0.0)
    history_days: Mapped[int] = mapped_column(Integer, default=7)
    all_impacts: Mapped[bool] = mapped_column(Boolean, default=False)
    can_export: Mapped[bool] = mapped_column(Boolean, default=False)
    has_alerts: Mapped[bool] = mapped_column(Boolean, default=False)
    description: Mapped[str] = mapped_column(String(300), default="")

    def __str__(self) -> str:
        return self.name


class User(SoftDeleteMixin, Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(primary_key=True)
    email: Mapped[str] = mapped_column(String(200), unique=True, index=True)
    password_hash: Mapped[str] = mapped_column(String(300))
    full_name: Mapped[str] = mapped_column(String(120), default="")
    is_admin: Mapped[bool] = mapped_column(Boolean, default=False)
    plan_id: Mapped[int] = mapped_column(ForeignKey("subscription_plans.id"))
    created_at: Mapped[dt.datetime] = mapped_column(DateTime, default=utcnow)

    plan: Mapped[SubscriptionPlan] = relationship(lazy="joined")


class NewsSource(SoftDeleteMixin, Base):
    __tablename__ = "news_sources"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(100), unique=True)
    feed_url: Mapped[str] = mapped_column(String(500))
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)

    def __str__(self) -> str:
        return self.name


class NewsArticle(SoftDeleteMixin, Base):
    __tablename__ = "news_articles"

    id: Mapped[int] = mapped_column(primary_key=True)
    source_id: Mapped[int] = mapped_column(ForeignKey("news_sources.id"), index=True)
    title: Mapped[str] = mapped_column(String(500))
    summary: Mapped[str] = mapped_column(Text, default="")
    url: Mapped[str] = mapped_column(String(1000), unique=True)
    published_at: Mapped[dt.datetime] = mapped_column(DateTime, index=True)
    tags: Mapped[str] = mapped_column(String(200), default="")  # comma separated

    source: Mapped[NewsSource] = relationship(lazy="joined")


class EconomicEvent(SoftDeleteMixin, Base):
    __tablename__ = "economic_events"

    id: Mapped[int] = mapped_column(primary_key=True)
    external_key: Mapped[str] = mapped_column(String(400), unique=True)
    event_time: Mapped[dt.datetime] = mapped_column(DateTime, index=True)
    country: Mapped[str] = mapped_column(String(3))
    currency: Mapped[str] = mapped_column(String(3), default="")
    title: Mapped[str] = mapped_column(String(300))
    impact: Mapped[int] = mapped_column(Integer, default=1)  # 1 low, 2 medium, 3 high
    actual: Mapped[Optional[str]] = mapped_column(String(40), nullable=True)
    forecast: Mapped[Optional[str]] = mapped_column(String(40), nullable=True)
    previous: Mapped[Optional[str]] = mapped_column(String(40), nullable=True)
    source: Mapped[str] = mapped_column(String(40), default="manual")


class EarningsReport(SoftDeleteMixin, Base):
    __tablename__ = "earnings_reports"

    id: Mapped[int] = mapped_column(primary_key=True)
    external_key: Mapped[str] = mapped_column(String(100), unique=True)
    report_date: Mapped[dt.date] = mapped_column(Date, index=True)
    symbol: Mapped[str] = mapped_column(String(16), index=True)
    company: Mapped[str] = mapped_column(String(200), default="")
    time_of_day: Mapped[str] = mapped_column(String(10), default="unknown")  # bmo / amc / unknown
    fiscal_quarter: Mapped[Optional[str]] = mapped_column(String(30), nullable=True)
    eps_forecast: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    eps_actual: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    eps_prev_year: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    revenue_forecast: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    revenue_actual: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    analysts: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    market_cap: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    source: Mapped[str] = mapped_column(String(40), default="manual")


class ActivityLog(Base):
    """Written by an event consumer: an audit trail of everything that happened in the system."""
    __tablename__ = "activity_log"

    id: Mapped[int] = mapped_column(primary_key=True)
    created_at: Mapped[dt.datetime] = mapped_column(DateTime, default=utcnow, index=True)
    event_type: Mapped[str] = mapped_column(String(60))
    message: Mapped[str] = mapped_column(String(500))


class Alert(Base):
    """Written by a different event consumer: notable results (big surprises, high-impact data)."""
    __tablename__ = "alerts"

    id: Mapped[int] = mapped_column(primary_key=True)
    created_at: Mapped[dt.datetime] = mapped_column(DateTime, default=utcnow, index=True)
    kind: Mapped[str] = mapped_column(String(20))  # economic / earnings
    importance: Mapped[int] = mapped_column(Integer, default=2)
    message: Mapped[str] = mapped_column(String(500))
