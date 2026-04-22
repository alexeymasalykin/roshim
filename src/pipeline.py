"""Pipeline orchestrator: raw query → list[Company]. Observability via PipelineContext."""
from __future__ import annotations

import asyncio
import logging
import time
import uuid
from collections.abc import Awaitable, Callable

from src import settings
from src.agents.classifier import Classifier
from src.agents.query_parser import QueryParser
from src.agents.scraper import PageScraper
from src.agents.search import SearchAgent
from src.cache import DiskCache
from src.http_client import HttpxClient, close_http_client
from src.llm_client import LLMClient
from src.merge import merge_by_identity
from src.models import Company, CompanyExtraction, PipelineContext, StageStats

logger = logging.getLogger(__name__)

StageCallback = Callable[[StageStats], Awaitable[None]]


class Pipeline:
    def __init__(self):
        cache = DiskCache(settings.CACHE_DIR)
        llm = LLMClient(api_key=settings.OPENROUTER_API_KEY)
        self._parser = QueryParser(llm, cache)
        self._search = SearchAgent(cache)
        self._scraper = PageScraper(cache, HttpxClient())
        self._classifier = Classifier(llm, cache)

    async def run(
        self,
        raw: str,
        on_stage: StageCallback | None = None,
    ) -> tuple[list[Company], PipelineContext]:
        """Run full pipeline. If on_stage is provided, it's awaited after every
        StageStats is appended to ctx.stages — used by the web layer for SSE."""
        ctx = PipelineContext(trace_id=uuid.uuid4().hex[:8], query_raw=raw)
        t0 = time.monotonic()

        async def _notify() -> None:
            if on_stage and ctx.stages:
                await on_stage(ctx.stages[-1])

        try:
            parsed = await self._parser.parse(raw, ctx)
            await _notify()
            search_results = await self._search.search(parsed, ctx)
            await _notify()
            urls = [r.url for r in search_results]
            pages = await self._scraper.fetch(urls, ctx)
            await _notify()

            # Classify — parallelized via asyncio.gather (semaphore inside Classifier)
            t_cls = time.monotonic()
            extractions_nested = await asyncio.gather(
                *(self._classifier.classify(p, parsed, ctx) for p in pages),
                return_exceptions=False,
            )
            extractions: list[CompanyExtraction] = []
            for nested in extractions_nested:
                extractions.extend(nested)
            ctx.stages.append(StageStats(
                stage="classifier", in_count=len(pages), out_count=len(extractions),
                duration_ms=int((time.monotonic() - t_cls) * 1000),
            ))
            await _notify()

            # Filter
            filtered: list[CompanyExtraction] = []
            for e in extractions:
                if not e.sells_target_product:
                    ctx.reject("filter", e.name_raw, "sells_target_product=False")
                    continue
                if e.confidence < settings.MIN_CONFIDENCE_THRESHOLD:
                    ctx.reject("filter", e.name_raw,
                               f"confidence<{settings.MIN_CONFIDENCE_THRESHOLD}")
                    continue
                filtered.append(e)

            # Merge
            t_merge = time.monotonic()
            companies = merge_by_identity(filtered)
            ctx.stages.append(StageStats(
                stage="merge", in_count=len(filtered), out_count=len(companies),
                duration_ms=int((time.monotonic() - t_merge) * 1000),
            ))
            await _notify()

            total_ms = int((time.monotonic() - t0) * 1000)
            total_cost = sum(s.cost_usd for s in ctx.stages)
            if not companies:
                logger.warning(
                    "pipeline yielded 0 companies in %d ms (cost=$%.4f). "
                    "Check debug_%s.json rejected[] for reasons.",
                    total_ms, total_cost, ctx.trace_id,
                )
            else:
                logger.info("pipeline done: %d companies in %d ms, cost=$%.4f",
                            len(companies), total_ms, total_cost)
            return companies, ctx
        finally:
            await close_http_client()
