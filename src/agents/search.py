"""Search agent helpers: RRF scoring and domain dedup. Full agent added in Task 11."""
from __future__ import annotations

from collections import defaultdict
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from src.models import SearchResult


def _rrf_score(positions: list[int]) -> float:
    """Reciprocal Rank Fusion: sum of 1/(60 + position) across occurrences."""
    return sum(1 / (60 + p) for p in positions)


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

    # Split by domain aggregator status
    domain_urls: dict[str, list[str]] = defaultdict(list)
    for url in per_url:
        domain_urls[first_seen[url].domain].append(url)

    winners: list["SearchResult"] = []
    for domain, urls in domain_urls.items():
        if domain in aggregator_whitelist:
            winners.extend(first_seen[u] for u in urls)
        else:
            best_url = max(urls, key=lambda u: _rrf_score(per_url[u]))
            winners.append(first_seen[best_url])
    return winners
