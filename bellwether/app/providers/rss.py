"""News provider: reads any RSS 2.0 / Atom feed (real articles from financial publishers)."""
import datetime as dt
import html
import re
from email.utils import parsedate_to_datetime

import httpx
from defusedxml import ElementTree as SafeET

from .base import NewsItem

_TAG_RE = re.compile(r"<[^>]+>")
_WS_RE = re.compile(r"\s+")


def clean_text(value: str | None, limit: int = 600) -> str:
    text = html.unescape(_TAG_RE.sub(" ", value or ""))
    text = _WS_RE.sub(" ", text).strip()
    return text[:limit]


def _parse_date(value: str | None) -> dt.datetime | None:
    if not value:
        return None
    value = value.strip()
    try:
        parsed = parsedate_to_datetime(value)  # RFC 822 (RSS)
    except (TypeError, ValueError):
        try:
            parsed = dt.datetime.fromisoformat(value.replace("Z", "+00:00"))  # ISO (Atom)
        except ValueError:
            return None
    if parsed.tzinfo is not None:
        parsed = parsed.astimezone(dt.timezone.utc).replace(tzinfo=None)
    return parsed


def _text(node, tag: str) -> str | None:
    child = node.find(tag)
    return child.text if child is not None and child.text else None


def parse_feed(xml_text: str | bytes) -> list[NewsItem]:
    """Parse RSS or Atom XML into NewsItem objects (invalid items are skipped)."""
    root = SafeET.fromstring(xml_text)
    items: list[NewsItem] = []
    now = dt.datetime.now(dt.timezone.utc).replace(tzinfo=None)

    for node in list(root.iter("item")) + list(root.iter("{http://www.w3.org/2005/Atom}entry")):
        title = clean_text(_text(node, "title") or _text(node, "{*}title"), 500)
        link = _text(node, "link")
        if not link:  # Atom: <link href="..."/>
            link_node = node.find("{*}link")
            link = link_node.get("href") if link_node is not None else None
        link = (link or "").strip()
        if not title or not link.lower().startswith(("http://", "https://")):
            continue
        summary = clean_text(
            _text(node, "description") or _text(node, "{*}summary") or _text(node, "{*}content")
        )
        published = (
            _parse_date(_text(node, "pubDate"))
            or _parse_date(_text(node, "{*}published"))
            or _parse_date(_text(node, "{*}updated"))
            or now
        )
        items.append(NewsItem(title=title, summary=summary, url=link[:1000], published_at=published))
    return items


class RssNewsProvider:
    def __init__(self, client: httpx.Client) -> None:
        self.client = client

    def fetch(self, feed_url: str) -> list[NewsItem]:
        response = self.client.get(feed_url, headers={"Accept": "application/rss+xml, application/xml, text/xml"})
        response.raise_for_status()
        return parse_feed(response.content)
