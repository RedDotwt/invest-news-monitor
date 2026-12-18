"""Dependency injection (FastAPI `Depends`): database session, current user and all services."""
from typing import Iterator

from fastapi import Depends, HTTPException, Request
from sqlalchemy.orm import Session

from .container import Container
from .models import SubscriptionPlan, User
from .repositories import (
    ActivityRepository, AlertRepository, EarningsRepository, EconomicEventRepository,
    NewsArticleRepository, NewsSourceRepository, PlanRepository, UserRepository,
)
from .security import new_csrf_token, tokens_match
from .services.auth import AuthService
from .services.calendar import CalendarService
from .services.earnings import EarningsService
from .services.ingestion import IngestionService
from .services.news import AlertService, NewsService
from .services.plans import PlanService


class RedirectToLogin(Exception):
    """Raised by HTML pages that need a signed-in user; converted to a redirect in main.py."""


def get_container(request: Request) -> Container:
    return request.app.state.container


def get_db(container: Container = Depends(get_container)) -> Iterator[Session]:
    db = container.session_factory()
    try:
        yield db
    finally:
        db.close()


# ----------------------------------------------------------------------- services
def get_plan_service(db: Session = Depends(get_db), c: Container = Depends(get_container)) -> PlanService:
    return PlanService(PlanRepository(db), UserRepository(db), c.bus)


def get_auth_service(db: Session = Depends(get_db), plans: PlanService = Depends(get_plan_service)) -> AuthService:
    return AuthService(UserRepository(db), plans)


def get_calendar_service(db: Session = Depends(get_db), c: Container = Depends(get_container)) -> CalendarService:
    return CalendarService(EconomicEventRepository(db), c.cache, c.settings.cache_ttl_seconds)


def get_earnings_service(db: Session = Depends(get_db), c: Container = Depends(get_container)) -> EarningsService:
    return EarningsService(EarningsRepository(db), c.cache, c.settings.cache_ttl_seconds)


def get_news_service(db: Session = Depends(get_db), c: Container = Depends(get_container)) -> NewsService:
    return NewsService(NewsArticleRepository(db), c.cache, c.settings.cache_ttl_seconds)


def get_alert_service(db: Session = Depends(get_db)) -> AlertService:
    return AlertService(AlertRepository(db))


def get_ingestion_service(db: Session = Depends(get_db), c: Container = Depends(get_container)) -> IngestionService:
    return build_ingestion_service(db, c)


def build_ingestion_service(db: Session, c: Container) -> IngestionService:
    s = c.settings
    return IngestionService(
        NewsSourceRepository(db), NewsArticleRepository(db), EconomicEventRepository(db),
        EarningsRepository(db), c.news_provider, c.economic_provider, c.nasdaq_provider, c.finnhub_provider,
        c.bus, s.earnings_days_back, s.earnings_days_ahead, s.earnings_top_n,
        request_delay=s.provider_delay_seconds,
    )


def get_activity_repository(db: Session = Depends(get_db)) -> ActivityRepository:
    return ActivityRepository(db)


# ------------------------------------------------------------------ current user
def get_optional_user(request: Request, db: Session = Depends(get_db)) -> User | None:
    user_id = request.session.get("user_id")
    return UserRepository(db).get(user_id) if user_id else None


def require_user_api(user: User | None = Depends(get_optional_user)) -> User:
    if user is None:
        raise HTTPException(status_code=401, detail="Sign in to continue.")
    return user


def require_user_page(user: User | None = Depends(get_optional_user)) -> User:
    if user is None:
        raise RedirectToLogin()
    return user


def require_admin(user: User = Depends(require_user_page)) -> User:
    if not user.is_admin:
        raise HTTPException(status_code=403, detail="Administrator access only.")
    return user


def get_viewer_plan(user: User | None = Depends(get_optional_user),
                    plans: PlanService = Depends(get_plan_service)) -> SubscriptionPlan:
    """Anonymous visitors get the default (free) plan."""
    return user.plan if user else plans.default_plan()


# -------------------------------------------------------------------------- CSRF
def csrf_token(request: Request) -> str:
    token = request.session.get("csrf")
    if not token:
        token = request.session["csrf"] = new_csrf_token()
    return token


def check_csrf(request: Request, submitted: str | None) -> None:
    if not tokens_match(request.session.get("csrf"), submitted):
        raise HTTPException(status_code=403, detail="Invalid or missing CSRF token. Reload the page and retry.")
