# Chem Supplier Search — инструкции для Claude Code

## Что это

MVP мультиагентной системы поиска химпоставщиков в РФ. Тестовое задание,
**не production**. Вход — строка вещества, выход — Excel-отчёт.

Ключевые документы:
- [README.md](README.md) — quickstart, ADRs, security notes
- [HOW_IT_WORKS.md](HOW_IT_WORKS.md) — описание для пользователя (нетехническое)
- [ARCHITECTURE.md](ARCHITECTURE.md) — описание для разработчика (агенты, поток данных)
- [deploy/README.md](deploy/README.md) — инструкция деплоя за reverse-proxy

## Запуск

```bash
# CLI (main entrypoint)
.venv/bin/python main.py "Перекись водорода техническая 60%"

# Web UI (demo front, FastAPI + Tailwind/Alpine, no build step)
.venv/bin/python serve.py                        # http://127.0.0.1:8000

.venv/bin/pytest tests/ -v                       # unit-тесты
.venv/bin/pytest tests/test_smoke.py -v -s       # e2e (нужен .env)
```

## Архитектура в 30 секунд

Модульный монолит + Protocol-based адаптеры. `Pipeline` оркестрирует 7 шагов:

```
raw → QueryParser → SearchAgent(Yandex) → DomainDeduper
    → PageScraper → Classifier → merge_by_identity → ReportGenerator
```

Каждый агент — класс с узким Protocol. Замена LLM/HTTP/Search = подмена
адаптера, не переделка ядра.

Web-слой (`src/web/`) — тонкая FastAPI-обёртка. `POST /api/search` кладёт job
в in-memory store и запускает `Pipeline` как asyncio.Task; браузер подписывается
на `GET /api/jobs/{id}/stream` (SSE) и получает stage-события через callback,
прокинутый в `Pipeline.run(on_stage=…)`. Excel отдаётся из `/api/jobs/{id}/excel`.
БД/очередей нет — состояние живёт в памяти процесса. Перезапуск = потеря job'ов
(это осознанно — demo-слой).

## Что НЕ делать

- **Не менять prompts** в `src/agents/classifier.py` или `src/agents/query_parser.py`
  БЕЗ бампа `CLASSIFIER_PROMPT_VERSION` / `QUERY_PARSER_PROMPT_VERSION` в
  `src/settings.py`. Иначе cache отдаёт stale результаты.
- **Не использовать LangChain** (см. ADR-001). Своя Protocol-based абстракция —
  это позиция, не случайность.
- **Не ослаблять prompt-injection guardrails в Classifier** (`<page>` фенсинг,
  явное указание игнорировать инструкции внутри scraped контента).
- **Не убирать `_safe_cell` в ReportGenerator** — это защита от formula-injection.
- **Не коммитить `.env`** (уже в .gitignore, но помни).

## Cost / Model

- Classifier — `openai/gpt-5.4-mini` (~$0.15 cold run, 400K контекст).
  Выбрана эмпирически: Sonnet 4.5 даёт тот же recall за 3.6× дороже, Haiku 4.5
  ломается на сложных агрегатор-листингах. См. README «Cost / Models».
- QueryParser — `openai/gpt-4o-mini` (~$0.0002/run).
- Cache is a pipeline **seam**, не оптимизация. Warm-run дешевле cold в 20×.

## Calibration

Калибровочный тест: `"Перекись водорода техническая 60%"` → **≥4 из 6**
ожидаемых компаний, Химпром обязательно. См. `tests/test_smoke.py`.

Ожидаемые: Химпром (ПАО), Русский Торговый Холдинг, Лега, Девелопмент Групп,
Техплант (ХИТ), Инновация (Воронеж). Последние двое не всегда surfaces — нормально.

## Конвенции

- Python 3.11+ (тестируется на 3.12)
- Strict pydantic типизация, никакого `Any`
- Async везде, кроме чистых функций (`merge.py`, `search.py` helpers)
- Commits на английском: `type(scope): description`
- User-facing responses на русском, код на английском (из глобального CLAUDE.md)

## Dev-loop env flags

```bash
ROSHIM_SKIP_LLM=1      # classifier только из cache
ROSHIM_SKIP_SCRAPE=1   # scraper только из cache
ROSHIM_FAKE_SEARCH=fixtures/yandex.json    # офлайн-прогон
```

## Git identity

При коммитах использовать:
```bash
GIT_AUTHOR_NAME="Alex" GIT_AUTHOR_EMAIL="2061alex@gmail.com" \
GIT_COMMITTER_NAME="Alex" GIT_COMMITTER_EMAIL="2061alex@gmail.com" \
git commit -q -m "..."
```
(в local git config не писать — user's preference).
