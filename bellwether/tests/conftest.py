import datetime as dt
import re

import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.factory import create_app
from app.models import utcnow
from app.providers.base import EarningsItem, EconomicItem, NewsItem


class FakeNews:
    def __init__(self):
        now = utcnow()
        self.items = [
            NewsItem("Fed signals rate cut as inflation cools", "Powell said the Fed may cut.", "https://news.test/a", now),
            NewsItem("Chip maker earnings beat estimates", "Revenue above forecast.", "https://news.test/b", now),
        ]
        self.fail = False

    def fetch(self, url):
        if self.fail or "broken" in url:
            raise RuntimeError("feed unavailable")
        return list(self.items)


class FakeEconomic:
    def __init__(self):
        self.actual = None

    def fetch(self):
        today = utcnow().replace(hour=13, minute=30, second=0, microsecond=0)
        return [
            EconomicItem(today, "US", "USD", "Unemployment rate", 3, self.actual, "4.1%", "4.0%", "faireconomy"),
            EconomicItem(today, "US", "USD", "Consumer price index m/m", 3, None, "0.2%", "0.2%", "faireconomy"),
            EconomicItem(today + dt.timedelta(hours=2), "EU", "EUR", "Minor survey", 1, None, "1.0", "1.1", "faireconomy"),
            EconomicItem(today - dt.timedelta(days=30), "GB", "GBP", "Old GDP release", 3, "0.1%", "0.1%", "0.0%", "faireconomy"),
        ]


def last_sync_weekday() -> dt.date:
    """The last weekday the earnings sync covers (today + 14 days, moved back off a weekend)."""
    day = utcnow().date() + dt.timedelta(days=14)
    while day.weekday() >= 5:
        day -= dt.timedelta(days=1)
    return day


class FakeNasdaq:
    def __init__(self):
        self.fail = False
        self.calls = 0

    def fetch_day(self, day):
        self.calls += 1
        if self.fail:
            raise TimeoutError("The read operation timed out")
        return [
            EarningsItem("BIGCO", day, "Big Company", "amc", "Q4 2026", 2.0, None, 1.5, None, None, 14, 500e9, "nasdaq"),
            EarningsItem("SMALL", day, "Small Company", "bmo", "Q4 2026", 0.5, None, 0.4, None, None, 3, 1e9, "nasdaq"),
        ]


class FakeFinnhub:
    def __init__(self):
        self.enabled = True

    def fetch_range(self, start, end):
        return [EarningsItem("BIGCO", end, eps_actual=2.5, eps_forecast=2.0, revenue_actual=1.2e10,
                             revenue_forecast=1.1e10, source="finnhub")]


@pytest.fixture
def providers():
    return dict(news_provider=FakeNews(), economic_provider=FakeEconomic(), nasdaq_provider=FakeNasdaq(),
                finnhub_provider=FakeFinnhub())


@pytest.fixture
def app(providers, tmp_path):
    settings = Settings(database_url="sqlite://", auto_sync=False, log_dir=str(tmp_path / "logs"),
                        secret_key="test-secret", admin_email="admin@test.local", admin_password="AdminPass123!",
                        cache_ttl_seconds=30, provider_delay_seconds=0)
    return create_app(settings, **providers)


@pytest.fixture
def client(app):
    with TestClient(app) as test_client:
        yield test_client


@pytest.fixture
def container(app):
    return app.state.container


def csrf_from(html: str) -> str:
    return re.search(r'name="csrf_token" value="([^"]+)"', html).group(1)


def sign_in(client: TestClient, email: str, password: str):
    token = csrf_from(client.get("/login").text)
    return client.post("/login", data={"email": email, "password": password, "csrf_token": token},
                       follow_redirects=False)


@pytest.fixture
def admin_client(client):
    response = sign_in(client, "admin@test.local", "AdminPass123!")
    assert response.status_code == 303
    return client


@pytest.fixture
def sync_all(client, container):
    """Run the real ingestion service with fake providers."""
    from app.deps import build_ingestion_service
    with container.session_factory() as db:
        results = build_ingestion_service(db, container).sync_all()
    return results
