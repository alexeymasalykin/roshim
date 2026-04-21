"""QueryParser: raw query → ParsedQuery via gpt-4o-mini, with disk cache."""
from __future__ import annotations

import logging
import time

from src import settings
from src.cache import DiskCache
from src.llm_client import LLMClient
from src.models import ParsedQuery, PipelineContext, StageStats

logger = logging.getLogger(__name__)

_PROMPT = """Ты парсер запросов на поиск химпоставщиков РФ для Яндекс-поиска.
Задача — разобрать запрос И сгенерировать 4 РАЗНЫЕ поисковые формулировки,
каждая с уклоном на свой тип источника. Разнообразие формулировок важнее
глубины одной — мелкие B2B-трейдеры находятся только по специфичным запросам.

Верни СТРОГИЙ JSON:
{
  "raw": "<оригинальный запрос>",
  "substance": "<основное вещество, по-русски>",
  "grade": "<марка/сорт, или null>",
  "concentration": "<концентрация с единицей, или null>",
  "volume": "<объём/фасовка, или null>",
  "synonyms": ["<русские и международные синонимы названия, включая аббревиатуры>"],
  "search_queries": [
    "<q1: коммерческий — substance + grade + concentration + 'купить' + 'цена'>",
    "<q2: крупные производители БЕЗ концентрации — только substance + 'ПАО' + 'завод' + 'химкомбинат' + 'Россия'. Цель — найти заводы-производители, которые часто не пишут концентрацию на главной странице.>",
    "<q3: оптовые трейдеры — substance + concentration + 'оптом' + 'поставщики' + 'трейдер'>",
    "<q4: b2b-агрегаторы — substance + concentration + 'site:pulscen.ru' ИЛИ 'site:rusprofile.ru'>"
  ]
}

Правила:
- РОВНО 4 search_queries, каждая ≤80 символов.
- Все — на русском.
- q2 — БЕЗ концентрации/марки, широкий поиск производителя (иначе главные страницы заводов не попадают в выдачу).
- q4 — обязательно с Яндекс-оператором site:<домен>.
- Для перекиси водорода синонимы: ["H2O2", "пергидроль", "перекись", "hydrogen peroxide"].
- НЕ дубли — каждая фокусируется на своём сегменте выдачи.
- Без markdown, без пояснений — только JSON."""


class QueryParser:
    def __init__(self, llm: LLMClient, cache: DiskCache):
        self._llm = llm
        self._cache = cache

    async def parse(self, raw: str, ctx: PipelineContext) -> ParsedQuery:
        t0 = time.monotonic()
        cache_key = self._cache.hash_key(
            f"{raw}:{settings.MODEL_PARSER}:{settings.QUERY_PARSER_PROMPT_VERSION}"
        )
        cached = self._cache.get_json("query_parser", cache_key)
        if cached is not None:
            parsed = ParsedQuery.model_validate(cached)
            ctx.stages.append(StageStats(
                stage="query_parser", in_count=1, out_count=1,
                duration_ms=int((time.monotonic() - t0) * 1000),
                cost_usd=0.0,
            ))
            return parsed

        result = await self._llm.complete(
            messages=[
                {"role": "system", "content": _PROMPT},
                {"role": "user", "content": raw},
            ],
            model=settings.MODEL_PARSER,
            response_model=ParsedQuery,
        )
        parsed: ParsedQuery = result.content  # type: ignore[assignment]
        parsed = parsed.model_copy(update={"raw": raw})
        self._cache.set_json("query_parser", cache_key, parsed.model_dump(mode="json"))

        ctx.stages.append(StageStats(
            stage="query_parser", in_count=1, out_count=1,
            duration_ms=int((time.monotonic() - t0) * 1000),
            cost_usd=result.cost_usd,
        ))
        logger.info("parsed: substance=%s, queries=%d",
                    parsed.substance, len(parsed.search_queries))
        return parsed
