"""OFFLINE demo data for presentations when the internet is not available.

Everything created here is clearly fictional (source='demo', fictional companies, '[demo]' labels).
The real data comes from `python -m app.cli sync` / the automatic background sync.
"""
import datetime as dt

from .container import Container
from .models import EarningsReport, EconomicEvent, NewsArticle, NewsSource, utcnow

ECONOMIC = [
    # (day offset, hour, country, title, impact, actual, forecast, previous)
    (-2, 13, "US", "Consumer price index m/m", 3, "0.3%", "0.2%", "0.2%"),
    (-2, 13, "US", "Initial jobless claims", 2, "231K", "225K", "220K"),
    (-1, 9, "EU", "Industrial production m/m", 2, "-0.4%", "-0.1%", "0.3%"),
    (-1, 13, "US", "Retail sales m/m", 3, "0.6%", "0.4%", "0.2%"),
    (-1, 15, "US", "Business inventories m/m", 1, "0.1%", "0.1%", "0.2%"),
    (0, 7, "GB", "GDP m/m", 3, "0.1%", "0.2%", "-0.1%"),
    (0, 9, "EU", "ECB President speaks", 2, None, None, None),
    (0, 13, "US", "Unemployment rate", 3, "3.9%", "4.1%", "4.0%"),
    (0, 13, "US", "Non-farm employment change", 3, None, "175K", "210K"),
    (0, 15, "US", "Consumer sentiment", 2, None, "71.5", "70.2"),
    (0, 19, "US", "FOMC member speaks", 2, None, None, None),
    (1, 0, "JP", "Core machinery orders m/m", 1, None, "1.2%", "-0.9%"),
    (1, 8, "DE", "German ZEW economic sentiment", 2, None, "15.2", "13.8"),
    (1, 13, "US", "Producer price index m/m", 2, None, "0.2%", "0.3%"),
    (2, 13, "US", "Initial jobless claims", 2, None, "228K", "231K"),
    (2, 19, "US", "Federal funds rate decision", 3, None, "4.50%", "4.50%"),
    (3, 9, "EU", "Flash manufacturing PMI", 2, None, "46.1", "45.8"),
    (4, 7, "GB", "Retail sales m/m", 2, None, "0.3%", "-0.2%"),
]

EARNINGS = [
    # (day offset, symbol, company, time, eps_fc, eps_act, prev, rev_fc, rev_act, cap)
    (-1, "NWND", "Northwind Traders Inc.", "amc", 1.42, 1.61, 1.18, 8.2e9, 8.6e9, 412e9),
    (-1, "ACME", "Acme Industrial Holdings", "bmo", 0.88, 0.85, 0.80, 3.1e9, 3.05e9, 96e9),
    (-1, "GLBX", "Globex Software Corp.", "amc", 2.10, 2.11, 1.75, 5.4e9, 5.45e9, 188e9),
    (0, "INITC", "Initech Semiconductor", "bmo", 0.55, 0.41, 0.62, 2.2e9, 2.0e9, 74e9),
    (0, "WAYN", "Wayne Aerospace Group", "bmo", 3.05, 3.40, 2.60, 11.0e9, 11.9e9, 250e9),
    (0, "STRK", "Stark Energy Systems", "amc", 1.12, None, 0.95, 4.6e9, None, 58e9),
    (1, "UMBR", "Umbrella Health Sciences", "bmo", 4.20, None, 3.90, 9.8e9, None, 133e9),
    (1, "HOOL", "Hooli Cloud Services", "amc", 1.95, None, 1.60, 7.3e9, None, 305e9),
    (2, "CYBD", "Cyberdyne Robotics", "amc", 0.30, None, 0.22, 1.1e9, None, 21e9),
    (3, "SOYL", "Soylent Foods Co.", "bmo", 0.74, None, 0.70, 2.9e9, None, 17e9),
]

NEWS = [
    ("Rate decision looms as markets weigh slower inflation", "A fictional demo headline about the Fed and inflation.", "fed,inflation"),
    ("Northwind Traders beats quarterly earnings expectations", "Demo article: revenue and profit above analyst forecasts.", "earnings,stocks"),
    ("Oil edges lower as demand outlook softens", "Demo article about crude oil and OPEC.", "oil"),
    ("Treasury yields climb ahead of jobs report", "Demo article about bonds and the labor market.", "bonds,jobs"),
    ("Chipmaker warns of weaker quarter, shares slide", "Demo article about a semiconductor profit warning.", "earnings,tech,stocks"),
    ("Dollar steadies as traders await central bank signals", "Demo article about currencies.", "currency,fed"),
]


def seed_demo(container: Container) -> dict[str, int]:
    """Insert fictional demo rows (idempotent). Returns how many were created."""
    now = utcnow()
    today = now.replace(hour=0, minute=0, second=0, microsecond=0)
    created = {"economic": 0, "earnings": 0, "news": 0}
    with container.session_factory() as db:
        for offset, hour, country, title, impact, actual, forecast, previous in ECONOMIC:
            when = today + dt.timedelta(days=offset, hours=hour)
            key = f"demo|{when:%Y%m%d%H%M}|{country}|{title}"
            if db.query(EconomicEvent).filter_by(external_key=key).first():
                continue
            db.add(EconomicEvent(external_key=key, event_time=when, country=country, currency="",
                                 title=f"{title} [demo]", impact=impact, actual=actual, forecast=forecast,
                                 previous=previous, source="demo"))
            created["economic"] += 1
        for offset, symbol, company, tod, fc, act, prev, rfc, ract, cap in EARNINGS:
            day = (today + dt.timedelta(days=offset)).date()
            key = f"demo|{symbol}|{day}"
            if db.query(EarningsReport).filter_by(external_key=key).first():
                continue
            db.add(EarningsReport(external_key=key, report_date=day, symbol=symbol, company=company,
                                  time_of_day=tod, fiscal_quarter="Q4 2026", eps_forecast=fc, eps_actual=act,
                                  eps_prev_year=prev, revenue_forecast=rfc, revenue_actual=ract, analysts=14,
                                  market_cap=cap, source="demo"))
            created["earnings"] += 1
        source = db.query(NewsSource).filter_by(name="Demo Wire").first()
        if source is None:
            source = NewsSource(name="Demo Wire", feed_url="https://example.invalid/demo", is_active=False)
            db.add(source)
            db.flush()
        for index, (title, summary, tags) in enumerate(NEWS):
            url = f"https://example.invalid/demo/{index}"
            if db.query(NewsArticle).filter_by(url=url).first():
                continue
            db.add(NewsArticle(source_id=source.id, title=f"{title} [demo]", summary=summary, url=url,
                               published_at=now - dt.timedelta(hours=index * 3 + 1), tags=tags))
            created["news"] += 1
        db.commit()
    return created
