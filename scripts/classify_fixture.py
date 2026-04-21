"""Manual classifier smoke: run on local HTML fixture, print extractions."""
from __future__ import annotations

import argparse
import asyncio
from pathlib import Path
from urllib.parse import urlparse

from src import settings
from src.agents.classifier import Classifier
from src.agents.scraper import _html_to_text, extract_hints
from src.agents.search import is_aggregator_domain
from src.cache import DiskCache
from src.llm_client import LLMClient
from src.models import ParsedQuery, PipelineContext, ScrapedPage


async def main(fixture_path: Path, url: str) -> None:
    html = fixture_path.read_text(encoding="utf-8", errors="replace")
    text, title, footer = _html_to_text(html)
    domain = urlparse(url).netloc.lower().removeprefix("www.")
    is_agg = is_aggregator_domain(domain, settings.AGGREGATOR_WHITELIST)
    limit = (settings.MAX_PAGE_TEXT_CHARS_AGGREGATOR
             if is_agg else settings.MAX_PAGE_TEXT_CHARS)

    page = ScrapedPage(
        url=url, domain=domain, is_aggregator=is_agg,
        status_code=200, title=title, text=text[:limit],
        html_footer=footer, prefilter_hints=extract_hints(html),
    )
    q = ParsedQuery(
        raw="Перекись водорода техническая 60%",
        substance="Перекись водорода",
        grade="техническая",
        concentration="60%",
        synonyms=["H2O2", "пергидроль", "перекись"],
        search_queries=[],
    )
    ctx = PipelineContext(trace_id="fix", query_raw=q.raw)

    llm = LLMClient(api_key=settings.OPENROUTER_API_KEY)
    cache = DiskCache(settings.CACHE_DIR)
    classifier = Classifier(llm, cache)

    extractions = await classifier.classify(page, q, ctx)
    print(f"\n=== {fixture_path.name} ({'aggregator' if is_agg else 'single'}) ===")
    print(f"hints: phones={len(page.prefilter_hints.phones)}, "
          f"emails={len(page.prefilter_hints.emails)}, "
          f"inns={len(page.prefilter_hints.inns)}")
    print(f"→ {len(extractions)} extractions:")
    for e in extractions:
        print(f"  [{e.confidence:.2f}] {e.name_raw} ({e.company_type}) "
              f"sells={e.sells_target_product} "
              f"phones={len(e.phones)} emails={len(e.emails)}")
        print(f"        reason: {e.reasoning[:140]}")
    if ctx.rejected:
        print("\nRejected:")
        for r in ctx.rejected:
            print(f"  [{r.stage}] {r.identifier}: {r.reason}")


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("fixture", type=Path)
    p.add_argument("url")
    args = p.parse_args()
    asyncio.run(main(args.fixture, args.url))
