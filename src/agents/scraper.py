"""PageScraper: async fetch, HTML→text, regex prefilter for phones/emails/ИНН."""
from __future__ import annotations

import asyncio
import logging
import re
import time
from urllib.parse import urlparse

from bs4 import BeautifulSoup

from src import settings
from src.agents.search import is_aggregator_domain
from src.cache import DiskCache
from src.http_client import HttpxClient
from src.models import PipelineContext, PrefilterHints, ScrapedPage, StageStats

logger = logging.getLogger(__name__)

_PHONE_RE = re.compile(
    r"(?:\+7|8)[\s\-\(]?\d{3}[\s\-\)]?[\s\-]?\d{3}[\s\-]?\d{2}[\s\-]?\d{2}"
)
_EMAIL_RE = re.compile(r"[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}")
_INN_RE = re.compile(r"(?<!\d)(\d{10}|\d{12})(?!\d)")


def _dedup_preserve_order(items: list[str]) -> list[str]:
    seen: set[str] = set()
    out: list[str] = []
    for x in items:
        if x not in seen:
            out.append(x); seen.add(x)
    return out


def extract_hints(raw_html_or_text: str) -> PrefilterHints:
    """Regex-extract contacts from raw HTML or plain text."""
    phones = _dedup_preserve_order(_PHONE_RE.findall(raw_html_or_text))
    emails = _dedup_preserve_order(_EMAIL_RE.findall(raw_html_or_text))
    inns = _dedup_preserve_order(_INN_RE.findall(raw_html_or_text))
    return PrefilterHints(phones=phones, emails=emails, inns=inns)


def _html_to_text(html: str) -> tuple[str, str | None, str]:
    """(clean_text, title, html_footer) — CPU-blocking; run in asyncio.to_thread."""
    soup = BeautifulSoup(html, "lxml")
    for tag in soup(["script", "style", "noscript"]):
        tag.decompose()
    title = None
    if soup.title and soup.title.string:
        title = soup.title.string.strip()
    text = soup.get_text(separator=" ", strip=True)
    text = re.sub(r"\s+", " ", text)
    footer = html[-settings.HTML_FOOTER_CHARS:]
    return text, title, footer


class PageScraper:
    def __init__(self, cache: DiskCache, http: HttpxClient | None = None):
        self._cache = cache
        self._http = http or HttpxClient()
        self._sem = asyncio.Semaphore(settings.SEM_SCRAPE)

    async def fetch(self, urls: list[str], ctx: PipelineContext) -> list[ScrapedPage]:
        t0 = time.monotonic()
        results = await asyncio.gather(
            *(self._fetch_one(u) for u in urls),
            return_exceptions=True,
        )
        pages: list[ScrapedPage] = []
        for url, r in zip(urls, results):
            if isinstance(r, Exception):
                ctx.reject("scraper", url, f"exception: {type(r).__name__}")
                continue
            if r.error or not r.text:
                ctx.reject("scraper", url, r.error or "empty-text")
                continue
            pages.append(r)

        ctx.stages.append(StageStats(
            stage="scraper", in_count=len(urls), out_count=len(pages),
            duration_ms=int((time.monotonic() - t0) * 1000),
        ))
        logger.info("scraper: %d URLs → %d pages", len(urls), len(pages))
        return pages

    async def _fetch_one(self, url: str) -> ScrapedPage:
        async with self._sem:
            domain = urlparse(url).netloc.lower().removeprefix("www.")
            is_aggregator = is_aggregator_domain(domain, settings.AGGREGATOR_WHITELIST)
            limit = (settings.MAX_PAGE_TEXT_CHARS_AGGREGATOR
                     if is_aggregator else settings.MAX_PAGE_TEXT_CHARS)

            key = self._cache.hash_key(url)
            cached = self._cache.get_bytes("pages", key)
            if cached is not None:
                html = cached.decode("utf-8", errors="replace")
                status = 200
            elif settings.SKIP_SCRAPE:
                return ScrapedPage(url=url, domain=domain, is_aggregator=is_aggregator,
                                   error="skip-scrape-no-cache")
            else:
                status, html = await self._http.get(url)
                if not html or status >= 400:
                    return ScrapedPage(
                        url=url, domain=domain, is_aggregator=is_aggregator,
                        status_code=status or None,
                        error=f"http-{status}",
                    )
                self._cache.set_bytes("pages", key, html.encode("utf-8"))

            text, title, footer = await asyncio.to_thread(_html_to_text, html)
            hints = extract_hints(html)  # regex on raw HTML catches tel:/mailto:
            return ScrapedPage(
                url=url, domain=domain,
                is_aggregator=is_aggregator,
                status_code=status,
                title=title,
                text=text[:limit],
                html_footer=footer,
                prefilter_hints=hints,
            )
