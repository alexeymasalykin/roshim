# tests/ — testing policy

## Что тестируем и чем

| Тип | Файлы | Что покрываем |
|---|---|---|
| **Unit** (всегда) | `test_merge.py`, `test_search_dedup.py`, `test_cache.py`, `test_prefilter.py` | Только чистые функции: `normalize_name`, `merge_by_identity`, RRF, dedup, cache roundtrip, regex-prefilter |
| **Smoke e2e** (только с ключами) | `test_smoke.py` | Полный pipeline на live API — калибровочный `"Перекись водорода техническая 60%"` → ≥4/6 + Химпром |

## Почему так мало

Owner явно запретил «полноценные тесты — только smoke на один кейс».
TDD применяется **исключительно к чистым функциям** где тесты реально защищают
от багов и не блокируют разработку mock'ами LLM/HTTP.

Для LLM/HTTP-агентов тесты бессмысленны — они бы проверяли моки, не поведение.
Полагаемся на smoke-тест + фикстурные прогоны (`scripts/classify_fixture.py`).

## Запуск

```bash
.venv/bin/pytest tests/ -v                   # только unit (без .env — 32 зелёных)
.venv/bin/pytest tests/test_smoke.py -v -s   # e2e (нужен .env с ключами)
```

## Когда расширять

**Добавляй unit-тест ТОЛЬКО если:**
- Это чистая функция (no I/O, детерминированный вход→выход)
- Логика нетривиальная (RRF score, normalize_name, regex-extraction)
- Баг уже есть и хочешь не повторять

**Не добавляй** если это:
- Обёртка над httpx/openai SDK — доверяй SDK
- Pipeline-integration — есть smoke-тест
- Getter/setter или прямая передача данных

## Фикстуры

`fixtures/` — HTML-снимки сайтов для manual classifier smoke через
`scripts/classify_fixture.py`. Файлы пересобираются вручную через curl
или `HttpxClient.get` — не автоматически. Годятся как **snapshot** поведения
Classifier на известных входах.

## Error budget smoke

`test_h2o2_calibration`:
- `assert "химпром" in names_blob` — обязательный
- `matched >= 4` из 6 ключевых слов — error budget spec §1

Недостающие (Техплант, Русский Торговый Холдинг, Инновация) — могут
попадаться непостоянно из-за rotation агрегатор-листингов. Не баг системы,
это дрифт входных данных Yandex-выдачи. См. spec §13 «Риски и планы Б».
