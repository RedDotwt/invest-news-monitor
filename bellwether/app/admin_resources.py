"""Declarative description of the admin CRUD screens (one entry per managed entity)."""
import dataclasses
import datetime as dt
import uuid
from typing import Any, Callable

from .models import EarningsReport, EconomicEvent, NewsArticle, NewsSource, SubscriptionPlan


@dataclasses.dataclass
class Field:
    name: str
    label: str
    kind: str  # text | textarea | int | float | bool | datetime | date | select | choice
    required: bool = True
    choices: list[tuple[str, str]] | None = None   # for kind == "choice"
    fk: str | None = None                          # resource key that provides the options (kind == "select")
    empty: Any = None                              # stored when an optional field is left blank
    help: str = ""


@dataclasses.dataclass
class Resource:
    key: str          # url segment
    entity: str       # name used in domain events / cache invalidation
    title: str
    model: type
    fields: list[Field]
    columns: list[tuple[str, str]]  # (heading, dotted attribute path)
    order_by: Any = None
    on_create: Callable[[dict], None] | None = None
    display: str = "id"             # attribute used as the label in FK drop-downs


def _manual_key(data: dict) -> None:
    data["external_key"] = f"manual|{uuid.uuid4().hex}"
    data["source"] = "manual"


IMPACT_CHOICES = [("1", "Low"), ("2", "Medium"), ("3", "High")]

RESOURCES: dict[str, Resource] = {r.key: r for r in [
    Resource(
        key="news-sources", entity="news_sources", title="News sources", model=NewsSource, display="name",
        fields=[
            Field("name", "Name", "text"),
            Field("feed_url", "RSS / Atom feed URL", "text", help="Public feed of a financial publisher."),
            Field("is_active", "Active", "bool", required=False),
        ],
        columns=[("Name", "name"), ("Feed URL", "feed_url"), ("Active", "is_active")],
        order_by=NewsSource.name,
    ),
    Resource(
        key="news-articles", entity="news_articles", title="News articles", model=NewsArticle, display="title",
        fields=[
            Field("source_id", "Source", "select", fk="news-sources"),
            Field("title", "Title", "text"),
            Field("url", "Article URL", "text"),
            Field("published_at", "Published (UTC)", "datetime"),
            Field("summary", "Summary", "textarea", required=False, empty=""),
            Field("tags", "Tags", "text", required=False, empty="", help="Comma separated, e.g. fed,inflation"),
        ],
        columns=[("Title", "title"), ("Source", "source.name"), ("Published (UTC)", "published_at"), ("Tags", "tags")],
        order_by=NewsArticle.published_at.desc(),
    ),
    Resource(
        key="economic-events", entity="economic_events", title="Economic events", model=EconomicEvent,
        on_create=_manual_key, display="title",
        fields=[
            Field("event_time", "Time (UTC)", "datetime"),
            Field("country", "Country code", "text", help="Two letters, e.g. US, EU, GB, JP."),
            Field("currency", "Currency", "text", required=False, empty=""),
            Field("title", "Event", "text"),
            Field("impact", "Impact", "choice", choices=IMPACT_CHOICES),
            Field("actual", "Actual", "text", required=False, help="Enter the released figure, e.g. 3.1%"),
            Field("forecast", "Forecast", "text", required=False),
            Field("previous", "Previous", "text", required=False),
        ],
        columns=[("Time (UTC)", "event_time"), ("Country", "country"), ("Event", "title"), ("Impact", "impact"),
                 ("Actual", "actual"), ("Forecast", "forecast"), ("Previous", "previous"), ("Source", "source")],
        order_by=EconomicEvent.event_time.desc(),
    ),
    Resource(
        key="earnings", entity="earnings_reports", title="Earnings reports", model=EarningsReport,
        on_create=_manual_key, display="symbol",
        fields=[
            Field("report_date", "Report date", "date"),
            Field("symbol", "Ticker", "text"),
            Field("company", "Company", "text", required=False, empty=""),
            Field("time_of_day", "Time of day", "choice",
                  choices=[("bmo", "Before market open"), ("amc", "After market close"), ("unknown", "Not supplied")]),
            Field("fiscal_quarter", "Fiscal quarter", "text", required=False),
            Field("eps_forecast", "EPS forecast", "float", required=False),
            Field("eps_actual", "EPS actual", "float", required=False),
            Field("eps_prev_year", "EPS last year", "float", required=False),
            Field("revenue_forecast", "Revenue forecast", "float", required=False),
            Field("revenue_actual", "Revenue actual", "float", required=False),
            Field("market_cap", "Market cap", "float", required=False),
        ],
        columns=[("Date", "report_date"), ("Ticker", "symbol"), ("Company", "company"),
                 ("EPS forecast", "eps_forecast"), ("EPS actual", "eps_actual"), ("Source", "source")],
        order_by=EarningsReport.report_date.desc(),
    ),
    Resource(
        key="plans", entity="subscription_plans", title="Subscription plans", model=SubscriptionPlan, display="name",
        fields=[
            Field("code", "Code", "text", help="Short unique code, e.g. pro"),
            Field("name", "Name", "text"),
            Field("price_eur", "Price per month (EUR)", "float"),
            Field("history_days", "Days of history", "int"),
            Field("all_impacts", "Shows low-impact events", "bool", required=False),
            Field("can_export", "CSV export", "bool", required=False),
            Field("has_alerts", "Result alerts", "bool", required=False),
            Field("description", "Description", "text", required=False, empty=""),
        ],
        columns=[("Code", "code"), ("Name", "name"), ("EUR / month", "price_eur"), ("History (days)", "history_days"),
                 ("Export", "can_export"), ("Alerts", "has_alerts")],
        order_by=SubscriptionPlan.price_eur,
    ),
]}


def parse_form(resource: Resource, form: dict[str, str]) -> tuple[dict[str, Any], dict[str, str]]:
    """Convert submitted strings to typed values. Returns (data, errors-by-field)."""
    data: dict[str, Any] = {}
    errors: dict[str, str] = {}
    for f in resource.fields:
        raw = (form.get(f.name) or "").strip()
        if f.kind == "bool":
            data[f.name] = f.name in form
            continue
        if not raw:
            if f.required:
                errors[f.name] = "This field is required."
            else:
                data[f.name] = f.empty
            continue
        try:
            if f.kind in ("text", "textarea"):
                data[f.name] = raw
            elif f.kind in ("int", "select"):
                data[f.name] = int(raw)
            elif f.kind == "float":
                data[f.name] = float(raw.replace(",", "."))
            elif f.kind == "datetime":
                data[f.name] = dt.datetime.fromisoformat(raw)
            elif f.kind == "date":
                data[f.name] = dt.date.fromisoformat(raw)
            elif f.kind == "choice":
                if raw not in {c[0] for c in f.choices or []}:
                    raise ValueError
                data[f.name] = int(raw) if f.name == "impact" else raw
        except ValueError:
            errors[f.name] = "Enter a valid value."
    if resource.key == "economic-events" and "country" in data and isinstance(data["country"], str):
        data["country"] = data["country"].upper()[:3]
    if resource.key == "earnings" and "symbol" in data and isinstance(data["symbol"], str):
        data["symbol"] = data["symbol"].upper()
    return data, errors


def input_value(field: Field, entity: Any) -> str:
    if entity is None:
        return ""
    value = getattr(entity, field.name, None)
    if value is None:
        return ""
    if isinstance(value, dt.datetime):
        return value.strftime("%Y-%m-%dT%H:%M")
    return str(value)
