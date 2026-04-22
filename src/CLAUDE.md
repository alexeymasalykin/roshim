# src/ — core library

## Модули

| Файл | Назначение |
|---|---|
| `models.py` | Pydantic: `ParsedQuery`, `SearchResult`, `ScrapedPage`, `CompanyExtraction`, `Company`, `PipelineContext` |
| `settings.py` | Константы + env flags. Меняешь промпт — бампаешь `*_PROMPT_VERSION` |
| `llm_client.py` | Async OpenAI SDK via OpenRouter + retry-лестница (direct → fence → strict) |
| `http_client.py` | Lazy async singleton httpx с SSL fallback на expired certs |
| `cache.py` | Disk cache (JSON + gzipped bytes). Namespaced по шагам pipeline |
| `merge.py` | Чистые функции: `normalize_name`, `merge_by_identity` |
| `pipeline.py` | Оркестратор — единое место, знающее порядок шагов |
| `report.py` | openpyxl + formula-injection defense + debug.json sibling. `write_to(buf)` — стрим в file-like для HTTP download |
| `agents/` | См. `agents/CLAUDE.md` |
| `web/` | FastAPI-обёртка: job queue в памяти, SSE-прогресс через `Pipeline.run(on_stage=…)`, CSP + rate/cost guards. Бизнес-логика только в Pipeline, никакой дублирующей. |

## Правила

### Типизация
- **Никакого `Any`.** Если нужно — Protocol или generic-TypeVar.
- Все I/O возвращают pydantic модели или tuple явных типов.
- `from __future__ import annotations` в каждом модуле.

### I/O
- Всё сетевое — `async`. Sync только в pure-функциях (`merge.py`, `search._rrf_score`).
- `BeautifulSoup` парсинг — через `asyncio.to_thread` (CPU-blocking на длинном HTML).
- `httpx.AsyncClient` — один singleton на процесс. Не создавай per-request.

### Cache (seam, не оптимизация)
Cache — часть контракта агентов. Ключ включает:
- URL (для scraper/classifier)
- model name (в classifier/parser)
- `*_PROMPT_VERSION` (см. `settings.py`)

**Меняешь промпт → бампай версию.** Иначе тишина + stale результаты в dev-loop.

### Observability
- Каждый шаг пишет `StageStats` в `PipelineContext.stages`.
- Отбросы — в `ctx.reject(stage, id, reason)`. Не через `raise`, не через silent skip.
- `debug_<trace_id>.json` рядом с xlsx — для grep'а «почему X не попал».

### Добавление зависимостей
- Думай три раза. Python stdlib широкая.
- Pinned версия в `requirements.txt`, иначе не принимай.
- Никаких LangChain / autogen / crewai (см. ADR-001 в README).
