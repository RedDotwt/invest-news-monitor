import datetime as dt

from app.providers import faireconomy, finnhub, nasdaq, rss
from app.security import hash_password, verify_password
from app.services.metrics import compare_actual, derive_tags, earnings_result, parse_value, surprise_pct


def test_parse_value():
    assert parse_value("0.2%") == 0.2
    assert parse_value("-1.2M") == -1_200_000
    assert parse_value("215K") == 215_000
    assert parse_value("$3.5B") == 3.5e9
    assert parse_value("") is None and parse_value(None) is None and parse_value("n/a") is None


def test_compare_actual_higher_is_better():
    assert compare_actual("0.4%", "0.2%", None, "Retail sales m/m") == ("above", "good")
    assert compare_actual("0.1%", "0.2%", None, "Retail sales m/m") == ("below", "bad")
    assert compare_actual("0.2%", "0.2%", None, "Retail sales m/m") == ("inline", "neutral")


def test_compare_actual_unemployment_lower_is_better():
    assert compare_actual("3.9%", "4.1%", None, "Unemployment rate") == ("below", "good")
    assert compare_actual("231K", "225K", None, "Initial jobless claims") == ("above", "bad")


def test_compare_falls_back_to_previous_and_handles_missing():
    assert compare_actual("1.2%", None, "1.0%", "GDP") == ("above", "good")
    assert compare_actual(None, "1.0%", "1.0%", "GDP") == (None, None)
    assert compare_actual("1.0%", None, None, "GDP") == (None, None)


def test_surprise_and_result():
    assert surprise_pct(1.61, 1.42) == 13.38
    assert surprise_pct(1.0, 0) is None and surprise_pct(None, 1.0) is None
    assert earnings_result(13.4) == "beat" and earnings_result(-5) == "miss"
    assert earnings_result(0.5) == "inline" and earnings_result(None) is None


def test_derive_tags():
    tags = derive_tags("Fed signals rate cut as inflation cools", "Treasury yields fall")
    assert {"fed", "inflation", "bonds"} <= set(tags)


def test_password_hash_roundtrip():
    stored = hash_password("secret-123")
    assert verify_password("secret-123", stored)
    assert not verify_password("wrong", stored)
    assert not verify_password("x", "garbage")


RSS = b"""<?xml version="1.0"?><rss version="2.0"><channel>
<item><title>Stocks &amp; bonds rally</title><link>https://example.com/1</link>
<description>&lt;p&gt;Markets rose &lt;b&gt;sharply&lt;/b&gt;.&lt;/p&gt;</description>
<pubDate>Wed, 16 Dec 2026 14:30:00 GMT</pubDate></item>
<item><title>No link here</title></item>
<item><title>Bad scheme</title><link>javascript:alert(1)</link></item>
</channel></rss>"""

ATOM = b"""<?xml version="1.0"?><feed xmlns="http://www.w3.org/2005/Atom">
<entry><title>Atom headline</title><link href="https://example.com/atom"/>
<summary>Short summary</summary><updated>2026-12-16T10:00:00Z</updated></entry></feed>"""


def test_rss_parsing_cleans_html_and_skips_invalid_items():
    items = rss.parse_feed(RSS)
    assert len(items) == 1
    assert items[0].title == "Stocks & bonds rally"
    assert items[0].summary == "Markets rose sharply ."
    assert items[0].published_at == dt.datetime(2026, 12, 16, 14, 30)


def test_atom_parsing():
    items = rss.parse_feed(ATOM)
    assert items[0].url == "https://example.com/atom" and items[0].published_at.hour == 10


def test_rss_rejects_entity_bomb():
    bomb = b'<?xml version="1.0"?><!DOCTYPE x [<!ENTITY a "aaaa"><!ENTITY b "&a;&a;&a;&a;">]><rss><channel><item><title>&b;</title><link>https://x.test</link></item></channel></rss>'
    try:
        rss.parse_feed(bomb)
    except Exception as exc:
        assert "entit" in str(exc).lower() or "forbidden" in str(exc).lower()
    else:
        raise AssertionError("entity declarations must be rejected")


def test_nasdaq_money_and_rows():
    assert nasdaq.parse_money("$1.23") == 1.23
    assert nasdaq.parse_money("($0.11)") == -0.11
    assert nasdaq.parse_money("$60,346,146,595") == 60346146595.0
    assert nasdaq.parse_money("N/A") is None
    payload = {"data": {"rows": [{"symbol": "nke", "name": "Nike, Inc.", "time": "time-after-hours",
                                  "epsForecast": "$0.11", "noOfEsts": "10", "lastYearEPS": "$0.14",
                                  "marketCap": "$60,346,146,595", "fiscalQuarterEnding": "Nov/2026"}]}}
    item = nasdaq.parse_rows(payload, dt.date(2026, 12, 18))[0]
    assert (item.symbol, item.time_of_day, item.eps_forecast, item.analysts) == ("NKE", "amc", 0.11, 10)
    assert nasdaq.parse_rows({"data": {"rows": None}}, dt.date(2026, 12, 18)) == []


def test_finnhub_payload():
    payload = {"earningsCalendar": [{"symbol": "AAPL", "date": "2026-12-18", "hour": "amc", "quarter": 4,
                                     "year": 2026, "epsActual": 2.1, "epsEstimate": 2.0,
                                     "revenueActual": 9e10, "revenueEstimate": 8.8e10}]}
    item = finnhub.parse_payload(payload)[0]
    assert (item.eps_actual, item.fiscal_quarter, item.time_of_day) == (2.1, "Q4 2026", "amc")


def test_faireconomy_payload():
    payload = [{"title": "CPI m/m", "country": "USD", "date": "2026-12-16T08:30:00-05:00", "impact": "High",
                "forecast": "0.2%", "previous": "0.1%"},
               {"title": "", "country": "EUR", "date": "2026-12-16T08:30:00-05:00"}]
    items = faireconomy.parse_events(payload)
    assert len(items) == 1
    assert items[0].event_time == dt.datetime(2026, 12, 16, 13, 30)  # converted to UTC
    assert (items[0].country, items[0].impact, items[0].actual) == ("US", 3, None)


def test_resilient_client_falls_back_to_curl_only_for_nasdaq(monkeypatch):
    import subprocess
    import httpx
    from app.providers import base

    client = base.ResilientClient(timeout=1)

    def stalls(*args, **kwargs):
        raise httpx.ReadTimeout("The read operation timed out")

    monkeypatch.setattr(client._client, "get", stalls)
    monkeypatch.setattr(base.shutil, "which", lambda name: "curl")
    calls = []

    def fake_run(command, **kwargs):
        calls.append(command)
        return subprocess.CompletedProcess(command, 0, stdout=b'{"data": {"rows": []}}\n200', stderr=b"")

    monkeypatch.setattr(base.subprocess, "run", fake_run)
    response = client.get("https://api.nasdaq.com/api/calendar/earnings", params={"date": "2026-12-18"})
    assert response.status_code == 200 and response.json() == {"data": {"rows": []}}
    assert "https://api.nasdaq.com/api/calendar/earnings?date=2026-12-18" in calls[0]
    client.get("https://api.nasdaq.com/api/calendar/earnings", params={"date": "2026-12-19"})
    assert len(calls) == 2          # host remembered: second request goes straight to curl

    try:                            # other hosts never use curl (their URLs may carry API keys)
        client.get("https://finnhub.io/api/v1/calendar/earnings", params={"token": "secret"})
    except httpx.ReadTimeout:
        pass
    else:
        raise AssertionError("must re-raise for non-nasdaq hosts")
    assert len(calls) == 2


def test_economic_feed_is_cached_and_reports_rate_limit():
    import httpx
    calls = []
    payload = [{"date": "2026-12-18T13:30:00-05:00", "title": "CPI", "country": "USD", "impact": "High"}]

    def handler(request):
        calls.append(str(request.url))
        return httpx.Response(200, json=payload)

    now = [0.0]
    provider = faireconomy.EconomicCalendarProvider(httpx.Client(transport=httpx.MockTransport(handler)),
                                                    clock=lambda: now[0])
    assert len(provider.fetch()) == 2  # two weekly URLs, one item each
    asked = len(calls)
    assert len(provider.fetch()) == 2 and len(calls) == asked  # served from the cache, no new requests
    now[0] += provider.MIN_INTERVAL + 1
    provider.fetch()
    assert len(calls) > asked

    limited = faireconomy.EconomicCalendarProvider(
        httpx.Client(transport=httpx.MockTransport(lambda r: httpx.Response(429))))
    try:
        limited.fetch()
        raise AssertionError("expected RateLimited")
    except faireconomy.RateLimited as exc:
        assert "saved events are kept" in str(exc)


def test_unreachable_nasdaq_is_paused_instead_of_timing_out_every_time(monkeypatch):
    import httpx
    from app.providers import base

    now = [0.0]
    client = base.ResilientClient(timeout=1, clock=lambda: now[0])
    attempts = []

    def refuses(*args, **kwargs):
        attempts.append(1)
        raise httpx.ConnectError("reset")

    monkeypatch.setattr(client._client, "get", refuses)
    monkeypatch.setattr(base.shutil, "which", lambda name: None)  # no curl: the Python client is the only try
    url = "https://api.nasdaq.com/api/calendar/earnings"
    for _ in range(3):
        try:
            client.get(url)
        except httpx.TransportError:
            pass
    assert len(attempts) == 1       # after the first failure the host is paused, no more waiting
    now[0] += client.PAUSE_SECONDS + 1
    try:
        client.get(url)
    except httpx.TransportError:
        pass
    assert len(attempts) == 2       # asked again once the pause is over
