import datetime as dt

from app.models import utcnow
from tests.conftest import csrf_from, sign_in


def week_params():
    start = utcnow().replace(hour=0, minute=0, second=0, microsecond=0) - dt.timedelta(days=1)
    return {"from": start.isoformat() + "Z", "to": (start + dt.timedelta(days=7)).isoformat() + "Z"}


# ------------------------------------------------------------------ public API
def test_calendar_free_plan_hides_low_impact_and_old_history(client, sync_all):
    data = client.get("/api/v1/calendar/events", params={**week_params(), "from": "2020-01-01T00:00:00Z",
                                                          "to": "2020-02-01T00:00:00Z"}).json()
    assert data["meta"]["restricted"] and data["items"] == []

    data = client.get("/api/v1/calendar/events", params=week_params()).json()
    titles = [i["title"] for i in data["items"]]
    assert "Unemployment rate" in titles and "Minor survey" not in titles   # impact 1 hidden on Free
    assert any("medium and high" in n for n in data["meta"]["notes"])


def test_calendar_item_shape_and_sentiment(client, sync_all, providers):
    from app.deps import build_ingestion_service
    providers["economic_provider"].actual = "3.9%"
    with client.app.state.container.session_factory() as db:
        build_ingestion_service(db, client.app.state.container).sync_economic()
    item = next(i for i in client.get("/api/v1/calendar/events", params=week_params()).json()["items"]
                if i["title"] == "Unemployment rate")
    assert item["actual"] == "3.9%" and item["direction"] == "below" and item["sentiment"] == "good"
    assert item["time"].endswith("Z")


def test_export_requires_paid_plan(client, sync_all):
    assert client.get("/api/v1/calendar/export.csv", params=week_params()).status_code == 403
    register(client, "reader@test.local")
    token = client.get("/api/v1/me").json()["csrf_token"]
    switch = client.post("/api/v1/me/plan", json={"plan_code": "pro"}, headers={"X-CSRF-Token": token})
    assert switch.status_code == 200 and switch.json()["plan"]["code"] == "pro"
    export = client.get("/api/v1/calendar/export.csv", params=week_params())
    assert export.status_code == 200 and "Unemployment rate" in export.text and "Minor survey" in export.text


def test_plan_switch_needs_login_and_csrf(client):
    assert client.post("/api/v1/me/plan", json={"plan_code": "pro"}).status_code == 401
    register(client, "csrf@test.local")
    assert client.post("/api/v1/me/plan", json={"plan_code": "pro"}).status_code == 403
    token = client.get("/api/v1/me").json()["csrf_token"]
    assert client.post("/api/v1/me/plan", json={"plan_code": "nope"}, headers={"X-CSRF-Token": token}).status_code == 404


def test_alerts_locked_until_premium(client, sync_all):
    assert client.get("/api/v1/alerts").json()["locked"] is True
    register(client, "alerts@test.local")
    token = client.get("/api/v1/me").json()["csrf_token"]
    client.post("/api/v1/me/plan", json={"plan_code": "premium"}, headers={"X-CSRF-Token": token})
    assert client.get("/api/v1/alerts").json()["locked"] is False


def test_earnings_endpoint_surprise(client, sync_all):
    from tests.conftest import last_sync_weekday
    today = last_sync_weekday()
    data = client.get("/api/v1/earnings", params={"from": today.isoformat(), "to": today.isoformat()}).json()
    big = next(i for i in data["items"] if i["symbol"] == "BIGCO")
    assert big["eps_actual"] == 2.5 and big["result"] == "beat" and big["eps_surprise_pct"] == 25.0
    small = next(i for i in data["items"] if i["symbol"] == "SMALL")
    assert small["result"] is None
    only_beats = client.get("/api/v1/earnings", params={"from": today.isoformat(), "to": today.isoformat(),
                                                        "result": "beat"}).json()["items"]
    assert [i["symbol"] for i in only_beats] == ["BIGCO"]


def test_news_search_and_tags(client, sync_all):
    data = client.get("/api/v1/news", params={"q": "chip"}).json()
    assert data["total"] == 1 and "earnings" in data["items"][0]["tags"]
    assert client.get("/api/v1/news", params={"tag": "fed"}).json()["total"] == 1
    assert {t["tag"] for t in client.get("/api/v1/news/tags").json()} >= {"fed", "earnings"}


def test_cache_serves_second_identical_request(client, sync_all, container):
    client.get("/api/v1/news")
    hits = container.cache.hits
    client.get("/api/v1/news")
    assert container.cache.hits == hits + 1


def test_pages_render(client):
    for path in ("/", "/earnings", "/news", "/plans", "/login", "/register"):
        assert client.get(path).status_code == 200, path
    assert client.get("/docs").status_code == 200


# ------------------------------------------------------------------------ auth
def register(client, email, password="password123"):
    token = csrf_from(client.get("/register").text)
    return client.post("/register", data={"email": email, "password": password, "full_name": "Test User",
                                          "csrf_token": token}, follow_redirects=False)


def test_register_validation_and_login(client):
    token = csrf_from(client.get("/register").text)
    bad = client.post("/register", data={"email": "nope", "password": "x", "csrf_token": token})
    assert bad.status_code == 422 and "valid email" in bad.text
    assert register(client, "new@test.local").status_code == 303
    duplicate = register(client, "new@test.local")
    assert duplicate.status_code == 422 and "already exists" in duplicate.text
    client.cookies.clear()
    assert sign_in(client, "new@test.local", "wrong-password").status_code == 401
    assert sign_in(client, "new@test.local", "password123").status_code == 303


def test_login_without_csrf_is_rejected(client):
    assert client.post("/login", data={"email": "a@b.c", "password": "x"}).status_code == 403


def test_open_redirect_is_blocked(client):
    register(client, "redir@test.local")
    client.cookies.clear()
    token = csrf_from(client.get("/login").text)
    r = client.post("/login", data={"email": "redir@test.local", "password": "password123",
                                    "csrf_token": token, "next": "https://evil.test"}, follow_redirects=False)
    assert r.headers["location"] == "/"


# ----------------------------------------------------------------------- admin
def test_admin_requires_login_and_admin_role(client):
    r = client.get("/admin", follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"].startswith("/login")
    register(client, "plain@test.local")
    assert client.get("/admin").status_code == 403


def test_admin_crud_with_foreign_key_and_soft_delete(admin_client, container):
    c = admin_client
    # --- source (entity 1)
    token = csrf_from(c.get("/admin/news-sources/new").text)
    r = c.post("/admin/news-sources/new", data={"name": "Test Wire", "feed_url": "https://x.test/rss",
                                                "is_active": "on", "csrf_token": token}, follow_redirects=False)
    assert r.status_code == 303
    from app.models import NewsSource
    with container.session_factory() as db:
        source = db.query(NewsSource).filter_by(name="Test Wire").one()
    # duplicate unique name -> friendly validation error, no crash
    dup = c.post("/admin/news-sources/new", data={"name": "Test Wire", "feed_url": "u", "csrf_token": token})
    assert dup.status_code == 422 and "already exists" in dup.text

    # --- article with FOREIGN KEY (entity 2)
    form = c.get("/admin/news-articles/new")
    assert "Test Wire" in form.text      # FK drop-down is populated
    data = {"source_id": source.id, "title": "Manual headline", "url": "https://x.test/manual",
            "published_at": "2026-12-17T10:00", "summary": "", "tags": "fed", "csrf_token": token}
    assert c.post("/admin/news-articles/new", data=data, follow_redirects=False).status_code == 303
    assert "Manual headline" in c.get("/admin/news-articles").text

    from app.models import NewsArticle
    with container.session_factory() as db:
        article = db.query(NewsArticle).filter_by(title="Manual headline").one()
    # --- update
    data["title"] = "Edited headline"
    assert c.post(f"/admin/news-articles/{article.id}/edit", data=data, follow_redirects=False).status_code == 303
    assert "Edited headline" in c.get("/admin/news-articles").text
    # --- logical delete, then restore
    assert c.post(f"/admin/news-articles/{article.id}/delete", data={"csrf_token": token},
                  follow_redirects=False).status_code == 303
    assert "Edited headline" not in c.get("/admin/news-articles").text
    assert "Edited headline" in c.get("/admin/news-articles?trash=1").text
    with container.session_factory() as db:
        assert db.get(NewsArticle, article.id) is not None          # row still physically exists
    c.post(f"/admin/news-articles/{article.id}/restore", data={"csrf_token": token})
    assert "Edited headline" in c.get("/admin/news-articles").text
    # invalid FK / required fields are reported
    bad = c.post("/admin/news-articles/new", data={**data, "source_id": 9999, "url": "https://x.test/other"})
    assert bad.status_code == 422


def test_admin_post_without_csrf_is_rejected(admin_client):
    assert admin_client.post("/admin/news-sources/new", data={"name": "x", "feed_url": "y"}).status_code == 403


def test_admin_can_enter_actual_and_public_api_shows_it(admin_client, container, sync_all):
    from app.models import EconomicEvent
    with container.session_factory() as db:
        ev = db.query(EconomicEvent).filter_by(title="Consumer price index m/m").one()
    page = admin_client.get(f"/admin/economic-events/{ev.id}/edit")
    token = csrf_from(page.text)
    data = {"event_time": ev.event_time.strftime("%Y-%m-%dT%H:%M"), "country": "us", "currency": "USD",
            "title": ev.title, "impact": "3", "actual": "0.4%", "forecast": "0.2%", "previous": "0.2%",
            "csrf_token": token}
    assert admin_client.post(f"/admin/economic-events/{ev.id}/edit", data=data, follow_redirects=False).status_code == 303
    items = admin_client.get("/api/v1/calendar/events", params=week_params()).json()["items"]
    item = next(i for i in items if i["id"] == ev.id)
    assert item["actual"] == "0.4%" and item["sentiment"] == "good"   # cache was invalidated by the event


def test_admin_dashboard_and_manual_sync(admin_client):
    page = admin_client.get("/admin")
    assert page.status_code == 200 and "Synchronise real data" in page.text
    token = csrf_from(page.text)
    r = admin_client.post("/admin/sync/economic", data={"csrf_token": token}, follow_redirects=True)
    assert r.status_code == 200 and "economic calendar" in r.text
