from sqlalchemy import select

from app.deps import build_ingestion_service
from app.models import ActivityLog, Alert, EconomicEvent, NewsArticle


def count(container, model):
    with container.session_factory() as db:
        return len(db.scalars(select(model)).all())


def test_news_dedup_by_url(client, container, providers):
    with container.session_factory() as db:
        service = build_ingestion_service(db, container)
        first = service.sync_news()
        second = service.sync_news()
    assert first.created == 2          # same two URLs from every source -> stored once
    assert second.created == 0


def test_failed_feed_does_not_stop_the_others(client, container, providers):
    from app.models import NewsSource
    with container.session_factory() as db:
        db.add(NewsSource(name="Broken", feed_url="https://broken.test/feed"))
        db.commit()
        result = build_ingestion_service(db, container).sync_news()
    assert result.created == 2 and any("Broken" in e for e in result.errors)


def test_events_are_consumed_by_independent_consumers(client, container, providers):
    providers["economic_provider"].actual = "3.9%"      # an ACTUAL value appears
    with container.session_factory() as db:
        build_ingestion_service(db, container).sync_economic()
    with container.session_factory() as db:
        types = {row.event_type for row in db.scalars(select(ActivityLog))}
        alerts = db.scalars(select(Alert)).all()
    assert {"EconomicEventsSynced", "ResultPublished"} <= types      # consumer 1: audit log
    assert any("Unemployment rate" in a.message for a in alerts)     # consumer 3: alert (high impact)


def test_cache_invalidated_by_event(client, container, providers):
    cache = container.cache
    cache.set("calendar:probe", 1)
    cache.set("news:probe", 1)
    with container.session_factory() as db:
        build_ingestion_service(db, container).sync_economic()
    assert cache.get("calendar:probe") is None      # consumer 2: cache invalidation
    assert cache.get("news:probe") == 1             # unrelated prefix untouched


def test_economic_sync_is_idempotent_and_respects_soft_delete(client, container, providers):
    with container.session_factory() as db:
        service = build_ingestion_service(db, container)
        assert service.sync_economic().created == 4
        assert service.sync_economic().created == 0
        event = db.scalars(select(EconomicEvent).where(EconomicEvent.title == "Minor survey")).one()
        event.deleted_at = event.event_time   # administrator removed it
        db.commit()
        again = service.sync_economic()
        assert again.created == 0 and again.updated == 0
        assert db.scalars(select(EconomicEvent).where(EconomicEvent.deleted_at.is_(None),
                                                      EconomicEvent.title == "Minor survey")).first() is None


def test_actual_is_never_erased_by_a_feed_without_it(client, container, providers):
    with container.session_factory() as db:
        service = build_ingestion_service(db, container)
        providers["economic_provider"].actual = "3.9%"
        service.sync_economic()
        providers["economic_provider"].actual = None
        service.sync_economic()
        event = db.scalars(select(EconomicEvent).where(EconomicEvent.title == "Unemployment rate")).one()
        assert event.actual == "3.9%"


def test_earnings_sync_merges_actuals_and_raises_alert(client, container, providers):
    with container.session_factory() as db:
        result = build_ingestion_service(db, container).sync_earnings()
    assert result.created > 0 and not result.errors
    with container.session_factory() as db:
        alerts = db.scalars(select(Alert)).all()
    assert any("BIGCO" in a.message and "+25.0%" in a.message for a in alerts)  # 2.5 vs 2.0 forecast


def test_earnings_fall_back_to_finnhub_when_nasdaq_is_unreachable(client, container, providers):
    from app.models import EarningsReport
    providers["nasdaq_provider"].fail = True
    with container.session_factory() as db:
        result = build_ingestion_service(db, container).sync_earnings()
        rows = db.scalars(select(EarningsReport)).all()
    # Finnhub's list is used for the day it covers; days without reports are simply empty (not errors),
    # and Nasdaq is asked only once instead of once per day (each failure would cost a timeout).
    assert [r.symbol for r in rows] == ["BIGCO"] and rows[0].eps_actual == 2.5
    assert result.created == 1 and result.errors == []
    assert providers["nasdaq_provider"].calls == 1


def test_earnings_errors_are_reported_when_nasdaq_fails_and_no_fallback(client, container, providers):
    providers["nasdaq_provider"].fail = True
    providers["finnhub_provider"] = None
    container.nasdaq_provider = providers["nasdaq_provider"]
    container.finnhub_provider = None
    with container.session_factory() as db:
        result = build_ingestion_service(db, container).sync_earnings()
    assert result.created == 0 and result.errors


def test_retired_source_is_switched_off_and_new_defaults_are_added(client, container):
    from app.bootstrap import seed_defaults
    from app.models import NewsSource
    with container.session_factory() as db:
        db.add(NewsSource(name="Yahoo Finance", feed_url="https://finance.yahoo.com/news/rssindex"))
        db.commit()
    seed_defaults(container)
    with container.session_factory() as db:
        yahoo = db.scalars(select(NewsSource).where(NewsSource.name == "Yahoo Finance")).one()
        names = {s.name for s in db.scalars(select(NewsSource))}
    assert yahoo.is_active is False and "BBC - Business" in names


def test_concurrent_syncs_are_serialised(client, container):
    """The background loop and the admin button must never write at the same time (SQLite 'database is locked')."""
    import threading
    import time
    from app.deps import build_ingestion_service

    active, peak, guard = [0], [0], threading.Lock()
    original = container.news_provider.fetch

    def slow_fetch(url):
        with guard:
            active[0] += 1
            peak[0] = max(peak[0], active[0])
        time.sleep(0.05)
        with guard:
            active[0] -= 1
        return original(url)

    container.news_provider.fetch = slow_fetch

    def run():
        with container.session_factory() as db:
            build_ingestion_service(db, container).sync_news()

    threads = [threading.Thread(target=run) for _ in range(3)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    assert peak[0] == 1
