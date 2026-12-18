"""User-facing REST API (JSON). The public pages are built on top of it with JavaScript."""
import datetime as dt

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request
from fastapi.responses import PlainTextResponse
from sqlalchemy.orm import Session

from ..deps import (
    csrf_token, get_alert_service, get_calendar_service, get_db, get_earnings_service,
    get_news_service, get_optional_user, get_plan_service, get_viewer_plan, require_user_api,
)
from ..models import SubscriptionPlan, User, utcnow
from ..repositories import NewsSourceRepository
from ..schemas import (
    AlertsOut, EarningsListOut, EconomicEventsOut, MeOut, NewsPageOut, PlanOut, SubscribeIn,
    TagCount, UserOut,
)
from ..security import tokens_match
from ..services.calendar import CalendarService
from ..services.earnings import EarningsService
from ..services.news import AlertService, NewsService
from ..services.plans import PlanService

router = APIRouter(prefix="/api/v1")


def to_naive_utc(value: dt.datetime) -> dt.datetime:
    if value.tzinfo is not None:
        value = value.astimezone(dt.timezone.utc).replace(tzinfo=None)
    return value


def default_range(start: dt.datetime | None, end: dt.datetime | None) -> tuple[dt.datetime, dt.datetime]:
    start = to_naive_utc(start) if start else utcnow().replace(hour=0, minute=0, second=0, microsecond=0)
    end = to_naive_utc(end) if end else start + dt.timedelta(days=7)
    if end <= start:
        raise HTTPException(status_code=422, detail="'to' must be later than 'from'.")
    return start, end


def split_countries(value: str | None) -> list[str]:
    return [c for c in (value or "").replace(" ", "").split(",") if c]


# ------------------------------------------------------------------ account / plans
@router.get("/me", response_model=MeOut, tags=["Account"])
def me(request: Request, user: User | None = Depends(get_optional_user),
       plan: SubscriptionPlan = Depends(get_viewer_plan)):
    return MeOut(authenticated=user is not None,
                 user=UserOut.model_validate(user) if user else None,
                 plan=PlanOut.model_validate(plan), csrf_token=csrf_token(request))


@router.get("/plans", response_model=list[PlanOut], tags=["Account"])
def list_plans(plans: PlanService = Depends(get_plan_service)):
    return plans.list_plans()


@router.post("/me/plan", response_model=UserOut, tags=["Account"])
def choose_plan(body: SubscribeIn, request: Request, user: User = Depends(require_user_api),
                plans: PlanService = Depends(get_plan_service),
                x_csrf_token: str | None = Header(default=None)):
    """Switch the signed-in user to another plan (billing is simulated)."""
    if not tokens_match(request.session.get("csrf"), x_csrf_token):
        raise HTTPException(status_code=403, detail="Invalid or missing CSRF token.")
    plans.subscribe(user, body.plan_code)
    return UserOut.model_validate(user)


# ------------------------------------------------------------------ economic calendar
@router.get("/calendar/events", response_model=EconomicEventsOut, tags=["Economic calendar"])
def calendar_events(
    start: dt.datetime | None = Query(None, alias="from", description="UTC or offset ISO date-time"),
    end: dt.datetime | None = Query(None, alias="to"),
    min_impact: int = Query(1, ge=1, le=3),
    countries: str | None = Query(None, description="Comma separated, e.g. US,EU"),
    q: str | None = Query(None, max_length=80),
    plan: SubscriptionPlan = Depends(get_viewer_plan),
    service: CalendarService = Depends(get_calendar_service),
):
    start, end = default_range(start, end)
    return service.get_events(start, end, plan, min_impact, split_countries(countries), q)


@router.get("/calendar/countries", response_model=list[str], tags=["Economic calendar"])
def calendar_countries(service: CalendarService = Depends(get_calendar_service)):
    return service.countries()


@router.get("/calendar/export.csv", response_class=PlainTextResponse, tags=["Economic calendar"])
def calendar_export(
    start: dt.datetime | None = Query(None, alias="from"),
    end: dt.datetime | None = Query(None, alias="to"),
    min_impact: int = Query(1, ge=1, le=3),
    countries: str | None = None,
    q: str | None = Query(None, max_length=80),
    plan: SubscriptionPlan = Depends(get_viewer_plan),
    service: CalendarService = Depends(get_calendar_service),
):
    start, end = default_range(start, end)
    csv_text = service.export_csv(start, end, plan, min_impact, split_countries(countries), q)
    return PlainTextResponse(csv_text, media_type="text/csv",
                             headers={"Content-Disposition": 'attachment; filename="economic-calendar.csv"'})


# ------------------------------------------------------------------ earnings
@router.get("/earnings", response_model=EarningsListOut, tags=["Earnings"])
def earnings(
    start: dt.date | None = Query(None, alias="from"),
    end: dt.date | None = Query(None, alias="to"),
    q: str | None = Query(None, max_length=60),
    result: str | None = Query(None, pattern="^(beat|miss|inline)$"),
    plan: SubscriptionPlan = Depends(get_viewer_plan),
    service: EarningsService = Depends(get_earnings_service),
):
    start = start or utcnow().date()
    end = end or start + dt.timedelta(days=6)
    if end < start:
        raise HTTPException(status_code=422, detail="'to' must not be earlier than 'from'.")
    return service.get_reports(start, end, plan, q, result)


# ------------------------------------------------------------------ news
@router.get("/news", response_model=NewsPageOut, tags=["News"])
def news(page: int = Query(1, ge=1), page_size: int = Query(20, ge=1, le=50),
         q: str | None = Query(None, max_length=80), tag: str | None = Query(None, max_length=30),
         source_id: int | None = None, service: NewsService = Depends(get_news_service)):
    return service.list_news(page, page_size, q, tag, source_id)


@router.get("/news/tags", response_model=list[TagCount], tags=["News"])
def news_tags(service: NewsService = Depends(get_news_service)):
    return service.popular_tags()


@router.get("/news/sources", tags=["News"])
def news_sources(db: Session = Depends(get_db)):
    return [{"id": s.id, "name": s.name} for s in NewsSourceRepository(db).active()]


# ------------------------------------------------------------------ alerts
@router.get("/alerts", response_model=AlertsOut, tags=["Alerts"])
def alerts(plan: SubscriptionPlan = Depends(get_viewer_plan), service: AlertService = Depends(get_alert_service)):
    return service.recent(plan)
