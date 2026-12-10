from __future__ import annotations

import json
import re
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from typing import Any
from urllib.parse import quote_plus, urlparse

import feedparser
import httpx
from bs4 import BeautifulSoup

from app.config import Settings


class NewsError(RuntimeError):
    pass


@dataclass(slots=True)
class NewsItem:
    title: str
    url: str
    summary: str
    published: str | None
    source: str
    category: str | None = None

    def as_dict(self) -> dict[str, Any]:
        return asdict(self)


def _plain_text(value: str | None, limit: int = 900) -> str:
    if not value:
        return ""
    text = BeautifulSoup(value, "html.parser").get_text(" ", strip=True)
    return re.sub(r"\s+", " ", text)[:limit]


def _published_time(entry: Any) -> str | None:
    value = getattr(entry, "published_parsed", None) or getattr(entry, "updated_parsed", None)
    if not value:
        return None
    try:
        return datetime(*value[:6], tzinfo=UTC).isoformat()
    except (TypeError, ValueError):
        return None


def _safe_http_url(url: str) -> str:
    parsed = urlparse(url)
    if parsed.scheme not in {"http", "https"} or not parsed.hostname:
        raise NewsError("Only public HTTP(S) URLs are supported")
    host = parsed.hostname.casefold()
    if host in {"localhost", "127.0.0.1", "::1"} or host.endswith(".local"):
        raise NewsError("Local URLs cannot be fetched")
    if parsed.username or parsed.password:
        raise NewsError("URLs with embedded credentials are not allowed")
    return url


class NewsCollector:
    def __init__(self, settings: Settings):
        self.settings = settings
        self.sources_path = settings.workspace_root / "data" / "news_sources.json"

    def list_sources(self) -> list[dict[str, Any]]:
        try:
            value = json.loads(self.sources_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            raise NewsError(f"Unable to load news source catalog: {exc}") from exc
        if not isinstance(value, list):
            raise NewsError("News source catalog must be a JSON list")
        return [source for source in value if isinstance(source, dict)]

    async def fetch_rss(self, feed_url: str, max_items: int = 12) -> list[dict[str, Any]]:
        feed_url = _safe_http_url(feed_url)
        limit = max(1, min(int(max_items), 30))
        async with httpx.AsyncClient(
            follow_redirects=True,
            timeout=httpx.Timeout(20.0),
            headers={"User-Agent": "DailyAINewsAgent/0.1 (+https://github.com/JH-corstreet)"},
        ) as client:
            response = await client.get(feed_url)
            response.raise_for_status()

        parsed = feedparser.parse(response.content)
        if parsed.bozo and not parsed.entries:
            raise NewsError(f"Feed could not be parsed: {feed_url}")

        feed_title = _plain_text(getattr(parsed.feed, "title", ""), limit=120) or "RSS"
        items: list[dict[str, Any]] = []
        for entry in parsed.entries[:limit]:
            url = str(getattr(entry, "link", "") or "")
            if not url.startswith(("http://", "https://")):
                continue
            items.append(
                NewsItem(
                    title=_plain_text(getattr(entry, "title", ""), limit=240) or "Untitled",
                    url=url,
                    summary=_plain_text(getattr(entry, "summary", "")),
                    published=_published_time(entry),
                    source=feed_title,
                ).as_dict()
            )
        return items

    async def search_news(self, query: str, max_results: int = 10) -> list[dict[str, Any]]:
        query = query.strip()
        if not query:
            raise NewsError("Search query cannot be blank")
        limit = max(1, min(int(max_results), 20))
        if self.settings.tavily_api_key:
            return await self._search_tavily(query, limit)
        return await self._search_google_news_rss(query, limit)

    async def _search_tavily(self, query: str, limit: int) -> list[dict[str, Any]]:
        payload = {
            "api_key": self.settings.tavily_api_key,
            "query": query,
            "topic": "news",
            "search_depth": "basic",
            "max_results": limit,
            "days": 7,
        }
        async with httpx.AsyncClient(timeout=httpx.Timeout(25.0)) as client:
            response = await client.post("https://api.tavily.com/search", json=payload)
            response.raise_for_status()
            data = response.json()
        items: list[dict[str, Any]] = []
        for result in data.get("results", [])[:limit]:
            items.append(
                NewsItem(
                    title=_plain_text(result.get("title"), limit=240) or "Untitled",
                    url=str(result.get("url", "")),
                    summary=_plain_text(result.get("content")),
                    published=result.get("published_date"),
                    source="Tavily Search",
                ).as_dict()
            )
        return items

    async def _search_google_news_rss(self, query: str, limit: int) -> list[dict[str, Any]]:
        url = f"https://news.google.com/rss/search?q={quote_plus(query)}&hl=en-US&gl=US&ceid=US:en"
        return await self.fetch_rss(url, max_items=limit)
