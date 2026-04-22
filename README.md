# Chem Supplier Search

MVP мультиагентной системы: по текстовому запросу находит поставщиков
химического сырья в РФ и выдаёт Excel-отчёт.

## Быстрый старт

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
cp .env.example .env   # заполни OPENROUTER_API_KEY, YC_API_KEY, YC_FOLDER_ID

# CLI
.venv/bin/python main.py "Перекись водорода техническая 60%"
# → examples/output_*.xlsx
# → examples/debug_<trace_id>.json

# Web UI (FastAPI + Tailwind/Alpine CDN, без билда)
.venv/bin/python serve.py          # http://127.0.0.1:8000
```

### Получение ключей

- **OpenRouter** (для LLM): [openrouter.ai](https://openrouter.ai), нужен депозит от $5.
- **Yandex Cloud Search API** (для поиска по Рунету):
  ```bash
  yc iam service-account create --name roshim-search
  yc resource-manager folder add-access-binding $(yc config get folder-id) \
    --role search-api.webSearch.user \
    --subject serviceAccount:$(yc iam service-account get roshim-search \
                               --format json | jq -r .id)
  yc iam api-key create --service-account-name roshim-search  # секрет один раз
  yc config get folder-id                                      # → YC_FOLDER_ID
  ```

## Архитектура

Модульный монолит с Protocol-based адаптерами (Hexagonal-light). Pipeline
оркестрирует 7 шагов, каждый шаг — класс с узким Protocol-интерфейсом:

1. **QueryParser** (gpt-4o-mini) — raw query → `substance`, `grade`, `synonyms`,
   4 разнообразные поисковые формулировки
2. **SearchAgent** (Yandex Cloud Search API v2) — до 4 запросов × top-20,
   base64-XML парсинг, disk cache
3. **DomainDeduper** — Reciprocal Rank Fusion по всем формулировкам,
   aggregator whitelist, cap по корневому домену агрегатора
4. **PageScraper** (httpx async + BeautifulSoup) — semaphore=5, timeout=10s,
   realistic UA; regex-prefilter извлекает phones/emails/ИНН в `PrefilterHints`
5. **Classifier** (claude-sonnet-4.5) — 1:N extractions per page (каталог →
   несколько компаний), classifier + contact extractor в одном LLM-вызове,
   prompt-injection guardrails через `<page>`-фенсинг
6. **merge_by_identity** — ключ ИНН → `normalize_name`, union контактов
7. **ReportGenerator** (openpyxl) — Excel с русскими лейблами, защита от
   formula-injection, sibling `debug_<trace_id>.json`

Архитектура с точки зрения пользователя: [`HOW_IT_WORKS.md`](HOW_IT_WORKS.md)
Архитектура с точки зрения разработчика: [`ARCHITECTURE.md`](ARCHITECTURE.md)
Деплой за reverse-proxy: [`deploy/README.md`](deploy/README.md)

## Architecture Decisions

- **ADR-001 No LangChain.** Свои Protocol-based абстракции. Контроль над
  промптами, предсказуемая стоимость, ноль framework lock-in.
- **ADR-002 Disk cache as pipeline seam.** Кэш — часть контракта агентов,
  не оптимизация. В dev-цикле 50+ прогонов за секунды, не минуты. Без кэша
  стоимость одного прогона Sonnet ~$0.40–0.80.
- **ADR-003 Classifier + ContactExtractor merged.** Regex-prefilter даёт
  hints до LLM, classifier валидирует и присваивает компаниям в одном
  вызове. ~40% экономии токенов vs два отдельных шага.
- **ADR-004 Imperative Pipeline, no DAG-runner.** YAGNI для MVP. Второй
  источник поиска (Google/Bing) добавляется новым `SearchAgentProtocol`-
  адаптером, без переделки ядра.
- **ADR-005 Domain dedup + aggregator whitelist + root-cap.** Для агрегаторов
  (pulscen, tiu, all.biz) dedup отключён, но применён cap по корневому
  домену (5 URL на `*.pulscen.ru` суммарно) — иначе `site:`-запросы заливают
  pipeline несоответствующими страницами каталога.
- **ADR-006 Mutable PipelineContext.** Контекст мутируется каждым шагом
  (`stages.append`, `reject`). Safe благодаря single-thread asyncio event loop.
  При переходе на multi-process/thread — заменить на per-stage returns.

## Dev-loop

```bash
# Прогон с полным cold-cache
.venv/bin/python main.py "Перекись водорода техническая 60%"

# Все HTTP/LLM из кэша (после первого прогона — мгновенно)
# — просто повторный запуск: SearchAgent/Scraper/Classifier сами читают кэш

# Без LLM (используется только classifier cache)
ROSHIM_SKIP_LLM=1 .venv/bin/python main.py "..."

# Без HTTP (только из кэша страниц)
ROSHIM_SKIP_SCRAPE=1 .venv/bin/python main.py "..."

# С фикстурным Yandex (офлайн, если подготовлен JSON)
ROSHIM_FAKE_SEARCH=fixtures/yandex.json .venv/bin/python main.py "..."
```

## Smoke-тест

```bash
.venv/bin/pytest tests/ -v                       # unit-тесты (всегда)
.venv/bin/pytest tests/test_smoke.py -v -s       # e2e (требует API keys)
```

## Debug

Рядом с каждым xlsx пишется `debug_<trace_id>.json`:

- `stages` — какой шаг сколько времени взял и сколько стоил (LLM tokens)
- `rejected` — все отброшенные элементы (URL/имя + причина)

Чтобы понять, почему компания X не попала в выдачу:

```bash
grep -iE "техплант|лега|инновация" examples/debug_*.json
```

## Security notes

Это **локальный CLI для одного пользователя**. Если планируешь запускать
как сервис — добавь минимум:

- Блокировку приватных IP в `HttpxClient.get` (сейчас `follow_redirects=True`
  без фильтра — attacker может сделать 302 на `169.254.169.254` metadata
  endpoint на cloud-инстансе)
- Ограничение размера response body в scraper (сейчас весь `r.text` в памяти)
- `pip-audit -r requirements.txt` перед деплоем

Applied в текущем коде:
- Prompt injection guardrails в Classifier (`<page>`-фенсинг + system rules)
- Excel formula-injection defense (`_safe_cell` префиксует `'` на `= @ \t \r`)
- `max_tokens=2500` cap на LLM output (защита от cost-blow-up на adversarial content)

## Cost / Models

- **Classifier = `openai/gpt-5.4-mini`** ($0.75 / $4.50 per 1M, 400K контекст). Стоимость ~$0.15 за cold-run на 30-40 страницах.
- Query parser = `openai/gpt-4o-mini` (~$0.0002 per run)
- Основная экономия идёт через disk cache: повторный прогон того же substance ~7 сек и $0.

### Выбор модели (эмпирически)

| Модель | Калибровка 4/6 | Cost | Примечание |
|---|---|---|---|
| Sonnet 4.5 | ✓ 4/6 | ~$0.54 | Стабильно, но дорого |
| Haiku 4.5 | ✗ 3/6 | ~$0.18 | Ломается JSON при 15-extractions prompt |
| **gpt-5.4-mini** | **✓ 4/6** | **~$0.15** | **Принята**: в 3.6× дешевле Sonnet, на прогоне h2o2 дал 85 компаний vs 48 у Sonnet, нашёл «Инновация» которую Sonnet пропускал |

Подробности эксперимента — в истории коммитов.

