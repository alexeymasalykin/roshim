"""Search agent: Yandex Cloud Search API + RRF dedup + disk cache."""
from __future__ import annotations

import base64
import json
import logging
import time
import xml.etree.ElementTree as ET
from collections import defaultdict
from typing import TYPE_CHECKING
from urllib.parse import urlparse

import httpx

from src import settings
from src.cache import DiskCache
from src.models import ParsedQuery, PipelineContext, SearchResult, StageStats

if TYPE_CHECKING:
    pass

logger = logging.getLogger(__name__)


def _rrf_score(positions: list[int]) -> float:
    """Reciprocal Rank Fusion: sum of 1/(60 + position) across occurrences."""
    return sum(1 / (60 + p) for p in positions)


def is_aggregator_domain(domain: str, whitelist: frozenset[str]) -> bool:
    """Match domain as exact or as suffix (to cover subdomains like lugansk.pulscen.ru)."""
    return _aggregator_root(domain, whitelist) is not None


def _aggregator_root(domain: str, whitelist: frozenset[str]) -> str | None:
    for agg in whitelist:
        if domain == agg or domain.endswith("." + agg):
            return agg
    return None


def is_blacklisted_domain(domain: str, blacklist: frozenset[str]) -> bool:
    """Same suffix-match logic as aggregators, for tender/registry domains."""
    return _aggregator_root(domain, blacklist) is not None


def _dedup_by_domain(
    results: list["SearchResult"],
    aggregator_whitelist: frozenset[str],
) -> list["SearchResult"]:
    """For each domain, keep URL with max RRF score. Skip dedup for whitelisted."""
    # Group positions per URL (URL may appear across multiple search_queries)
    per_url: dict[str, list[int]] = defaultdict(list)
    first_seen: dict[str, "SearchResult"] = {}
    for r in results:
        per_url[r.url].append(r.position)
        first_seen.setdefault(r.url, r)

    # Split: aggregator URLs keyed by ROOT aggregator domain (pulscen.ru covers all
    # subdomains like donetsk.pulscen.ru, lugansk.pulscen.ru); regular domains keyed
    # by their exact domain.
    agg_groups: dict[str, list[str]] = defaultdict(list)
    regular_groups: dict[str, list[str]] = defaultdict(list)
    for url in per_url:
        domain = first_seen[url].domain
        root = _aggregator_root(domain, aggregator_whitelist)
        if root is not None:
            agg_groups[root].append(url)
        else:
            regular_groups[domain].append(url)

    winners: list["SearchResult"] = []
    # Aggregators: cap per ROOT domain by top RRF (avoids `site:` noise)
    for _root, urls in agg_groups.items():
        ranked = sorted(urls, key=lambda u: _rrf_score(per_url[u]), reverse=True)
        winners.extend(first_seen[u] for u in ranked[:settings.MAX_URLS_PER_AGGREGATOR])
    # Regular domains: one URL per domain (best by RRF)
    for _domain, urls in regular_groups.items():
        best_url = max(urls, key=lambda u: _rrf_score(per_url[u]))
        winners.append(first_seen[best_url])
    return winners


def _parse_yc_xml(xml_bytes: bytes) -> list[dict]:
    """Extract [{url, title, snippet}] from YC Search API XML response."""
    root = ET.fromstring(xml_bytes)
    out: list[dict] = []
    for doc in root.findall(".//doc"):
        url_el = doc.find("url")
        title_el = doc.find("title")
        if url_el is None or not url_el.text:
            continue
        title = "".join(title_el.itertext()).strip() if title_el is not None else ""
        passages_el = doc.find("passages")
        snippet_parts: list[str] = []
        if passages_el is not None:
            for p in passages_el.findall("passage"):
                snippet_parts.append("".join(p.itertext()).strip())
        out.append({
            "url": url_el.text.strip(),
            "title": title,
            "snippet": " ".join(snippet_parts),
        })
    return out


class SearchAgent:
    def __init__(self, cache: DiskCache,
                 api_key: str = settings.YC_API_KEY,
                 folder_id: str = settings.YC_FOLDER_ID):
        self._cache = cache
        self._api_key = api_key
        self._folder_id = folder_id

    async def search(self, q: ParsedQuery, ctx: PipelineContext) -> list[SearchResult]:
        t0 = time.monotonic()
        queries = q.search_queries[: settings.MAX_SEARCH_QUERIES]
        all_results: list[SearchResult] = []

        if settings.FAKE_SEARCH_PATH:
            with open(settings.FAKE_SEARCH_PATH, encoding="utf-8") as f:
                payload = json.load(f)
            all_results = [SearchResult(**r) for r in payload]
        else:
            async with httpx.AsyncClient(
                timeout=httpx.Timeout(settings.HTTP_TIMEOUT_S)
            ) as client:
                for qi, text in enumerate(queries):
                    docs = await self._fetch_yandex(client, text)
                    for pos, item in enumerate(docs[: settings.YC_GROUPS_PER_PAGE]):
                        url = item["url"]
                        domain = urlparse(url).netloc.lower().removeprefix("www.")
                        all_results.append(SearchResult(
                            url=url, domain=domain,
                            title=item["title"],
                            snippet=item["snippet"],
                            position=pos, query_index=qi,
                        ))

        # Drop tender/registry-only domains before dedup: they are pure contract
        # records that Classifier rejects anyway, but filtering saves LLM cost.
        filtered: list[SearchResult] = []
        for r in all_results:
            if is_blacklisted_domain(r.domain, settings.TENDER_BLACKLIST):
                ctx.reject("search_blacklist", r.url, "tender-domain")
            else:
                filtered.append(r)

        deduped = _dedup_by_domain(filtered, settings.AGGREGATOR_WHITELIST)

        deduped_urls = {r.url for r in deduped}
        for r in filtered:
            if r.url not in deduped_urls:
                ctx.reject("search_dedup", r.url, "lost-to-rrf-winner")

        ctx.stages.append(StageStats(
            stage="search", in_count=len(queries), out_count=len(deduped),
            duration_ms=int((time.monotonic() - t0) * 1000),
        ))
        logger.info("search: %d queries → %d URLs → %d after dedup",
                    len(queries), len(all_results), len(deduped))
        return deduped

    async def _fetch_yandex(self, client: httpx.AsyncClient, query: str) -> list[dict]:
        """Returns list of {url, title, snippet} dicts."""
        key = self._cache.hash_key(f"yandex:{query}:{settings.YC_SEARCH_TYPE}")
        cached = self._cache.get_json("yandex", key)
        if cached is not None:
            logger.debug("yandex cache hit: %s", query)
            return cached  # type: ignore[return-value]

        body = {
            "query": {
                "searchType": settings.YC_SEARCH_TYPE,
                "queryText": query,
            },
            "groupSpec": {
                "groupMode": "GROUP_MODE_DEEP",
                "groupsOnPage": settings.YC_GROUPS_PER_PAGE,
                "docsInGroup": 1,
            },
            "folderId": self._folder_id,
            "responseFormat": "FORMAT_XML",
        }
        r = await client.post(
            settings.YC_SEARCH_URL,
            headers={
                "Authorization": f"Api-Key {self._api_key}",
                "Content-Type": "application/json",
            },
            json=body,
        )
        r.raise_for_status()
        raw_data = r.json().get("rawData")
        if not raw_data:
            logger.warning("yandex empty rawData for query: %s", query)
            return []
        xml_bytes = base64.b64decode(raw_data)
        docs = _parse_yc_xml(xml_bytes)
        self._cache.set_json("yandex", key, docs)
        return docs
