"""News queries (search, tag and source filters, pagination) and alerts for subscribers."""
import datetime as dt
from collections import Counter

from ..cache import TTLCache
from ..models import NewsArticle, SubscriptionPlan, utcnow
from ..repositories import AlertRepository, NewsArticleRepository
from ..schemas import AlertOut, AlertsOut, NewsOut, NewsPageOut, TagCount
from .calendar import as_utc

MAX_PAGE_SIZE = 50


class NewsService:
    def __init__(self, articles: NewsArticleRepository, cache: TTLCache, ttl: int = 60) -> None:
        self.articles = articles
        self.cache = cache
        self.ttl = ttl

    def list_news(self, page: int = 1, page_size: int = 20, q: str | None = None,
                  tag: str | None = None, source_id: int | None = None) -> NewsPageOut:
        page = max(page, 1)
        page_size = min(max(page_size, 1), MAX_PAGE_SIZE)
        key = f"news:list:{page}:{page_size}:{(q or '').lower()}:{tag or ''}:{source_id or ''}"

        def load() -> NewsPageOut:
            total, rows = self.articles.search(q, tag, source_id, page_size, (page - 1) * page_size)
            return NewsPageOut(total=total, page=page, page_size=page_size, items=[self._to_dto(a) for a in rows])

        return self.cache.get_or_set(key, load, self.ttl)

    def popular_tags(self, days: int = 7, limit: int = 10) -> list[TagCount]:
        def load() -> list[TagCount]:
            since = utcnow() - dt.timedelta(days=days)
            counter: Counter[str] = Counter()
            for tags in self.articles.tag_strings(since):
                counter.update(t for t in tags.split(",") if t)
            return [TagCount(tag=t, count=c) for t, c in counter.most_common(limit)]

        return self.cache.get_or_set("news:tags", load, 300)

    @staticmethod
    def _to_dto(a: NewsArticle) -> NewsOut:
        return NewsOut(id=a.id, title=a.title, summary=a.summary, url=a.url, source=a.source.name,
                       published_at=as_utc(a.published_at), tags=[t for t in a.tags.split(",") if t])


class AlertService:
    def __init__(self, alerts: AlertRepository) -> None:
        self.alerts = alerts

    def recent(self, plan: SubscriptionPlan, limit: int = 30) -> AlertsOut:
        """Alerts are a Premium feature: other plans get `locked=True` and no items."""
        if not plan.has_alerts:
            return AlertsOut(locked=True, items=[])
        return AlertsOut(locked=False, items=[
            AlertOut(id=a.id, created_at=as_utc(a.created_at), kind=a.kind, importance=a.importance,
                     message=a.message) for a in self.alerts.recent(limit)
        ])
