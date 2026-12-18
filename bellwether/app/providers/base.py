"""Plain data carriers returned by the external data providers, plus the shared HTTP client."""
import dataclasses
import datetime as dt
import logging
import shutil
import subprocess
import time
from urllib.parse import urlencode, urlparse

import httpx

logger = logging.getLogger(__name__)

BROWSER_UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/124.0 Safari/537.36"
)


def make_http_client(timeout: float = 15.0) -> httpx.Client:
    return httpx.Client(
        timeout=timeout,
        follow_redirects=True,
        headers={"User-Agent": BROWSER_UA, "Accept-Language": "en-US,en;q=0.9"},
    )


class ResilientClient:
    """httpx first. Some hosts (nasdaq.com) stall Python HTTP clients but answer the system `curl`
    (curl.exe ships with Windows 10/11). For those hosts only, a timeout switches to curl, and the
    host is remembered so the next requests go straight to curl.

    If the host cannot be reached at all (a network or VPN block), it is paused for a while, so a sync does not
    wait for a timeout once per request.
    """
    CURL_HOSTS = ("nasdaq.com",)
    PAUSE_SECONDS = 15 * 60

    def __init__(self, timeout: float = 15.0, clock=time.monotonic) -> None:
        self.timeout = timeout
        self.clock = clock
        self._client = make_http_client(timeout)
        self._curl_hosts: set[str] = set()
        self._paused_until: dict[str, float] = {}

    def get(self, url: str, params: dict | None = None, headers: dict | None = None) -> httpx.Response:
        host = urlparse(url).hostname or ""
        guarded = host.endswith(self.CURL_HOSTS)
        curl_allowed = guarded and shutil.which("curl") is not None
        if guarded and self._paused_until.get(host, 0) > self.clock():
            minutes = max(1, int((self._paused_until[host] - self.clock()) / 60))
            raise httpx.ConnectError(f"{host} is unreachable from this network (paused, next try in ~{minutes} min)")
        try:
            if curl_allowed and host in self._curl_hosts:
                response = self._curl_get(url, params, headers)
            else:
                try:
                    response = self._client.get(url, params=params, headers=headers)
                except (httpx.TimeoutException, httpx.TransportError) as exc:
                    if not curl_allowed:
                        raise
                    logger.warning("%s did not answer the Python client (%s); switching to curl",
                                   host, type(exc).__name__)
                    self._curl_hosts.add(host)
                    response = self._curl_get(url, params, headers)
        except (httpx.TimeoutException, httpx.TransportError):
            if guarded:
                self._paused_until[host] = self.clock() + self.PAUSE_SECONDS
                logger.warning("%s is unreachable; not asking it again for %d minutes", host,
                               self.PAUSE_SECONDS // 60)
            raise
        self._paused_until.pop(host, None)
        return response

    def _curl_get(self, url: str, params: dict | None, headers: dict | None) -> httpx.Response:
        full_url = url + ("?" + urlencode(params) if params else "")
        command = ["curl", "-sS", "-L", "--compressed", "--max-time", str(int(self.timeout)),
                   "-A", BROWSER_UA, "-w", "\n%{http_code}"]
        for name, value in (headers or {}).items():
            command += ["-H", f"{name}: {value}"]
        command.append(full_url)
        try:
            proc = subprocess.run(command, capture_output=True, timeout=self.timeout + 5)
        except (OSError, subprocess.TimeoutExpired) as exc:
            raise httpx.TransportError(f"curl could not run: {exc}") from exc
        if proc.returncode != 0:
            raise httpx.TransportError(f"curl failed: {proc.stderr.decode(errors='replace').strip()[:200]}")
        body, _, code = proc.stdout.rpartition(b"\n")
        return httpx.Response(int(code or 0), content=body, request=httpx.Request("GET", full_url))


@dataclasses.dataclass
class NewsItem:
    title: str
    summary: str
    url: str
    published_at: dt.datetime  # naive UTC


@dataclasses.dataclass
class EconomicItem:
    event_time: dt.datetime  # naive UTC
    country: str
    currency: str
    title: str
    impact: int
    actual: str | None
    forecast: str | None
    previous: str | None
    source: str

    @property
    def external_key(self) -> str:
        return f"{self.event_time:%Y%m%d%H%M}|{self.currency}|{self.title}"[:400]


@dataclasses.dataclass
class EarningsItem:
    symbol: str
    report_date: dt.date
    company: str = ""
    time_of_day: str = "unknown"
    fiscal_quarter: str | None = None
    eps_forecast: float | None = None
    eps_actual: float | None = None
    eps_prev_year: float | None = None
    revenue_forecast: float | None = None
    revenue_actual: float | None = None
    analysts: int | None = None
    market_cap: float | None = None
    source: str = ""

    @property
    def external_key(self) -> str:
        return f"{self.symbol}|{self.report_date.isoformat()}"
