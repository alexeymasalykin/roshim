# src/agents/ — pipeline-шаги

Каждый агент — тонкий адаптер за Protocol. Ядро (`Pipeline`) не знает про
конкретные реализации LLM/HTTP/Search.

## Агенты

- `query_parser.py` — gpt-4o-mini → `ParsedQuery` (substance + synonyms + 4-5 search queries)
- `search.py` — Yandex Cloud Search API v2 (base64+XML) + RRF dedup + aggregator root-cap
- `scraper.py` — async httpx + BS + regex prefilter phones/emails/ИНН
- `classifier.py` — LLM классификатор, 1:N компаний на страницу (объединённый с extractor)

## Обязательные правила

### При изменении промпта
1. Редактируй `_PROMPT` или `_SYSTEM_PROMPT`
2. **Бампни версию** в `src/settings.py`:
   - Classifier → `CLASSIFIER_PROMPT_VERSION`
   - QueryParser → `QUERY_PARSER_PROMPT_VERSION`
3. Прогон инвалидирует cache автоматически (ключ включает версию)

### Security guardrails в Classifier (не ослаблять)
- `_SYSTEM_PROMPT` содержит блок «БЕЗОПАСНОСТЬ — КРИТИЧНО» с явным указанием
  игнорировать инструкции внутри `<page>...</page>` — это prompt-injection defense.
- `_fence()` обёртывает scraped content и нейтрализует попытки escape через `</page>`.
- Не убирай — это защита от SEO-атак на LLM через контролируемые сайты.

### Регулярка в Scraper
- `_PHONE_RE`, `_EMAIL_RE`, `_INN_RE` — linear, без catastrophic backtracking.
- Если расширяешь — проверь на ReDoS (`timeit` на патологической строке).
- `extract_hints` работает с raw HTML, не с clean-текстом: `tel:` и `mailto:` важны.

### Search (Yandex)
- URL: `settings.YC_SEARCH_URL` (v2 endpoint).
- Ответ — base64 XML, парсим через stdlib `xml.etree.ElementTree` (lxml не нужен).
- `MAX_URLS_PER_AGGREGATOR = 5` применяется per ROOT-домен
  (т.е. `donetsk.pulscen.ru` + `lugansk.pulscen.ru` группируются под `pulscen.ru`).
- `TENDER_BLACKLIST` отсекает pure-tender домены ДО scraper.

### Classifier 1:N контракт
Classifier возвращает **`list[CompanyExtraction]`**, не один объект. На агрегаторе
(pulscen, tiu, regtorg, all.biz) — до 10 компаний на страницу. На моносайте — одна
или пустой список. Это покрыто моделью `_ClassifierResponse.extractions`.

## Debugging

- Classifier cache в `~/.roshim_cache/classifications/*.json`
- Файл = `sha1(url + model + CLASSIFIER_PROMPT_VERSION)`.json
- Чтобы force re-classify: удали конкретный файл или бампни версию

## Новый агент

1. Определи Protocol в самом классе (`class FooProtocol(Protocol): ...`)
2. Реализация получает все deps через `__init__` — никаких глобалов
3. Используй `ctx.reject(...)` для отбросов, `ctx.stages.append(StageStats(...))` для метрик
4. Если agent async + LLM — раздели на `_fetch()` (API) и `_parse()` (pure) — упрощает тест
