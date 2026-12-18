"""First-run data: subscription plans, the default news sources and the administrator account."""
import logging

from .container import Container
from .models import NewsSource
from .repositories import NewsSourceRepository, PlanRepository, UserRepository
from .services.auth import AuthService
from .services.plans import PlanService

logger = logging.getLogger(__name__)

# Real, public financial news feeds (editable later in the admin panel).
DEFAULT_SOURCES = [
    ("CNBC - Finance", "https://search.cnbc.com/rs/search/combinedcms/view.xml?partnerId=wrss01&id=10000664"),
    ("CNBC - Investing", "https://search.cnbc.com/rs/search/combinedcms/view.xml?partnerId=wrss01&id=15839069"),
    ("MarketWatch - Top stories", "https://feeds.content.dowjones.io/public/rss/mw_topstories"),
    ("MarketWatch - Market pulse", "https://feeds.content.dowjones.io/public/rss/mw_marketpulse"),
    ("BBC - Business", "https://feeds.bbci.co.uk/news/business/rss.xml"),
    ("NYT - Economy", "https://rss.nytimes.com/services/xml/rss/nyt/Economy.xml"),
    ("Federal Reserve - Press releases", "https://www.federalreserve.gov/feeds/press_all.xml"),
    ("Nasdaq - Markets", "https://www.nasdaq.com/feed/rssoutbound?category=Markets"),
]
# Feeds that no longer exist: switched off automatically when found in an older database.
RETIRED_FEED_URLS = ["https://finance.yahoo.com/news/rssindex"]


def seed_defaults(container: Container) -> None:
    with container.session_factory() as db:
        plans = PlanService(PlanRepository(db), UserRepository(db), container.bus)
        plans.seed_defaults()

        sources = NewsSourceRepository(db)
        existing = {src.name: src for src in sources.list(include_deleted=True, limit=1000)}
        added = 0
        for name, url in DEFAULT_SOURCES:
            if name not in existing:  # also adds new defaults to databases created by an older version
                sources.add(NewsSource(name=name, feed_url=url))
                added += 1
        for src in existing.values():
            if src.feed_url in RETIRED_FEED_URLS and src.is_active:
                src.is_active = False
        sources.commit()
        if added:
            logger.info("%d default news sources added", added)

        AuthService(UserRepository(db), plans).ensure_admin(container.settings)
