"""Repository layer: all database access (through the ORM). Soft-deleted rows are hidden by default."""
import datetime as dt
from typing import Generic, Optional, Sequence, TypeVar

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from .models import (
    ActivityLog, Alert, EarningsReport, EconomicEvent, NewsArticle, NewsSource,
    SubscriptionPlan, User, utcnow,
)

T = TypeVar("T")


class GenericRepository(Generic[T]):
    def __init__(self, db: Session, model: type[T]) -> None:
        self.db = db
        self.model = model

    def _select(self, include_deleted: bool = False):
        stmt = select(self.model)
        if not include_deleted and hasattr(self.model, "deleted_at"):
            stmt = stmt.where(self.model.deleted_at.is_(None))
        return stmt

    def get(self, entity_id: int, include_deleted: bool = False) -> Optional[T]:
        stmt = self._select(include_deleted).where(self.model.id == entity_id)
        return self.db.scalars(stmt).first()

    def list(self, include_deleted: bool = False, only_deleted: bool = False,
             limit: int = 50, offset: int = 0, order_by=None) -> Sequence[T]:
        stmt = self._select(include_deleted or only_deleted)
        if only_deleted:
            stmt = stmt.where(self.model.deleted_at.is_not(None))
        stmt = stmt.order_by(order_by if order_by is not None else self.model.id.desc())
        return self.db.scalars(stmt.limit(limit).offset(offset)).all()

    def count(self, only_deleted: bool = False) -> int:
        stmt = select(func.count()).select_from(self.model)
        if hasattr(self.model, "deleted_at"):
            stmt = stmt.where(
                self.model.deleted_at.is_not(None) if only_deleted else self.model.deleted_at.is_(None)
            )
        return self.db.scalar(stmt) or 0

    def add(self, entity: T) -> T:
        self.db.add(entity)
        self.db.flush()
        return entity

    def soft_delete(self, entity) -> None:
        entity.deleted_at = utcnow()

    def restore(self, entity) -> None:
        entity.deleted_at = None

    def commit(self) -> None:
        self.db.commit()

    def rollback(self) -> None:
        self.db.rollback()


class PlanRepository(GenericRepository[SubscriptionPlan]):
    def __init__(self, db: Session) -> None:
        super().__init__(db, SubscriptionPlan)

    def get_by_code(self, code: str) -> Optional[SubscriptionPlan]:
        return self.db.scalars(self._select().where(SubscriptionPlan.code == code)).first()

    def all_active(self) -> Sequence[SubscriptionPlan]:
        return self.db.scalars(self._select().order_by(SubscriptionPlan.price_eur)).all()


class UserRepository(GenericRepository[User]):
    def __init__(self, db: Session) -> None:
        super().__init__(db, User)

    def get_by_email(self, email: str) -> Optional[User]:
        return self.db.scalars(self._select().where(func.lower(User.email) == email.lower())).first()


class NewsSourceRepository(GenericRepository[NewsSource]):
    def __init__(self, db: Session) -> None:
        super().__init__(db, NewsSource)

    def active(self) -> Sequence[NewsSource]:
        return self.db.scalars(self._select().where(NewsSource.is_active.is_(True))).all()


class NewsArticleRepository(GenericRepository[NewsArticle]):
    def __init__(self, db: Session) -> None:
        super().__init__(db, NewsArticle)

    def url_exists(self, url: str) -> bool:
        # include soft-deleted rows: a deleted article must not be re-imported by the next sync
        return self.db.scalar(select(func.count()).select_from(NewsArticle).where(NewsArticle.url == url)) > 0

    def search(self, q: str | None, tag: str | None, source_id: int | None,
               limit: int, offset: int) -> tuple[int, Sequence[NewsArticle]]:
        stmt = self._select()
        if q:
            like = f"%{q.lower()}%"
            stmt = stmt.where(or_(func.lower(NewsArticle.title).like(like),
                                  func.lower(NewsArticle.summary).like(like)))
        if tag:
            stmt = stmt.where(func.lower("," + NewsArticle.tags + ",").like(f"%,{tag.lower()},%"))
        if source_id:
            stmt = stmt.where(NewsArticle.source_id == source_id)
        total = self.db.scalar(select(func.count()).select_from(stmt.subquery())) or 0
        rows = self.db.scalars(
            stmt.order_by(NewsArticle.published_at.desc()).limit(limit).offset(offset)
        ).all()
        return total, rows

    def tag_strings(self, since: dt.datetime) -> Sequence[str]:
        stmt = select(NewsArticle.tags).where(NewsArticle.deleted_at.is_(None), NewsArticle.published_at >= since)
        return self.db.scalars(stmt).all()


class EconomicEventRepository(GenericRepository[EconomicEvent]):
    def __init__(self, db: Session) -> None:
        super().__init__(db, EconomicEvent)

    def get_by_key(self, key: str) -> Optional[EconomicEvent]:
        # includes soft-deleted rows so that a deleted event is not recreated by the next sync
        return self.db.scalars(select(EconomicEvent).where(EconomicEvent.external_key == key)).first()

    def between(self, start: dt.datetime, end: dt.datetime, min_impact: int = 1,
                countries: list[str] | None = None, q: str | None = None,
                limit: int = 1000) -> Sequence[EconomicEvent]:
        stmt = self._select().where(
            EconomicEvent.event_time >= start, EconomicEvent.event_time < end,
            EconomicEvent.impact >= min_impact,
        )
        if countries:
            stmt = stmt.where(EconomicEvent.country.in_(countries))
        if q:
            stmt = stmt.where(func.lower(EconomicEvent.title).like(f"%{q.lower()}%"))
        return self.db.scalars(stmt.order_by(EconomicEvent.event_time, EconomicEvent.impact.desc()).limit(limit)).all()

    def countries(self) -> Sequence[str]:
        stmt = select(EconomicEvent.country).where(EconomicEvent.deleted_at.is_(None)).distinct()
        return sorted(self.db.scalars(stmt).all())


class EarningsRepository(GenericRepository[EarningsReport]):
    def __init__(self, db: Session) -> None:
        super().__init__(db, EarningsReport)

    def get_by_key(self, key: str) -> Optional[EarningsReport]:
        return self.db.scalars(select(EarningsReport).where(EarningsReport.external_key == key)).first()

    def between(self, start: dt.date, end: dt.date, q: str | None = None,
                limit: int = 2000) -> Sequence[EarningsReport]:
        stmt = self._select().where(EarningsReport.report_date >= start, EarningsReport.report_date <= end)
        if q:
            like = f"%{q.lower()}%"
            stmt = stmt.where(or_(func.lower(EarningsReport.symbol).like(like),
                                  func.lower(EarningsReport.company).like(like)))
        stmt = stmt.order_by(EarningsReport.report_date, EarningsReport.market_cap.desc())
        return self.db.scalars(stmt.limit(limit)).all()


class ActivityRepository(GenericRepository[ActivityLog]):
    def __init__(self, db: Session) -> None:
        super().__init__(db, ActivityLog)

    def recent(self, limit: int = 20) -> Sequence[ActivityLog]:
        return self.db.scalars(select(ActivityLog).order_by(ActivityLog.id.desc()).limit(limit)).all()

    def last_of_type(self, event_type: str) -> Optional[ActivityLog]:
        return self.db.scalars(
            select(ActivityLog).where(ActivityLog.event_type == event_type).order_by(ActivityLog.id.desc())
        ).first()


class AlertRepository(GenericRepository[Alert]):
    def __init__(self, db: Session) -> None:
        super().__init__(db, Alert)

    def recent(self, limit: int = 30) -> Sequence[Alert]:
        return self.db.scalars(select(Alert).order_by(Alert.id.desc()).limit(limit)).all()
