"""Configuration constants and environment-driven flags."""
from __future__ import annotations

import os
from pathlib import Path

from dotenv import load_dotenv

load_dotenv()

# ─── API ─────────────────────────────────────────────────────────────
OPENROUTER_API_KEY = os.getenv("OPENROUTER_API_KEY", "")
OPENROUTER_BASE_URL = "https://openrouter.ai/api/v1"
YC_API_KEY = os.getenv("YC_API_KEY", "")
YC_FOLDER_ID = os.getenv("YC_FOLDER_ID", "")
YC_SEARCH_URL = "https://searchapi.api.cloud.yandex.net/v2/web/search"

# ─── Models ─────────────────────────────────────────────────────────
MODEL_PARSER = "openai/gpt-4o-mini"
MODEL_CLASSIFIER = "openai/gpt-5.4-mini"   # cheapest capable: $0.75/$4.50 per 1M, 400K context

# LLM pricing (USD per 1M tokens) — for cost accounting
PRICE_GPT5_4_MINI_IN = 0.75
PRICE_GPT5_4_MINI_OUT = 4.50
PRICE_HAIKU_IN = 1.00
PRICE_HAIKU_OUT = 5.00
PRICE_SONNET_IN = 3.00
PRICE_SONNET_OUT = 15.00
PRICE_GPT4O_MINI_IN = 0.15
PRICE_GPT4O_MINI_OUT = 0.60

# ─── Yandex Cloud Search ────────────────────────────────────────────
YC_GROUPS_PER_PAGE = 20        # docs per query
MAX_SEARCH_QUERIES = 5          # 4 generic + optional 5th for brand-specific products
YC_SEARCH_TYPE = "SEARCH_TYPE_RU"

# ─── HTTP ───────────────────────────────────────────────────────────
HTTP_TIMEOUT_S = 10.0
HTTP_USER_AGENT = (
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/121.0.0.0 Safari/537.36"
)
HTTP_ACCEPT_LANG = "ru,en;q=0.8"

# ─── Concurrency ────────────────────────────────────────────────────
SEM_SCRAPE = 5
SEM_CLASSIFY = 3

# ─── Thresholds ─────────────────────────────────────────────────────
MIN_CONFIDENCE_THRESHOLD = 0.4
MAX_PAGE_TEXT_CHARS = 20_000              # regular domains
MAX_PAGE_TEXT_CHARS_AGGREGATOR = 40_000   # aggregators — long listings
HTML_FOOTER_CHARS = 3_000

# ─── Prompts (bump to invalidate corresponding cache) ───────────────
CLASSIFIER_PROMPT_VERSION = "v3"  # up to 15 companies + "read full listing" hint for gpt-5.4-mini
QUERY_PARSER_PROMPT_VERSION = "v3"  # bumped: brand-detection + optional 5th query

# ─── Aggregator whitelist (no dedup for these domains) ──────────────
AGGREGATOR_WHITELIST = frozenset({
    "pulscen.ru", "tiu.ru", "rusprofile.ru",
    "all.biz", "1000dosok.ru",
    "exist.ru", "tovarika.ru",
})
MAX_URLS_PER_AGGREGATOR = 5      # cap to avoid noise from `site:` queries

# ─── Tender / registry blacklist (no suppliers — pure contract records) ─────
# These domains contain tender/procurement records which Classifier correctly
# rejects as "госзакупки-контракт", but we save LLM cost by filtering earlier.
# Exception: b2b-center.ru is kept — it has tender listings AND real companies.
TENDER_BLACKLIST = frozenset({
    "zakupki.gov.ru", "tenderguru.ru", "tendermag.ru",
    "poisktenderov.ru", "tenderrus.ru", "vettorg.ru",
})

# ─── Cache ──────────────────────────────────────────────────────────
CACHE_DIR = Path(os.getenv("ROSHIM_CACHE_DIR", Path.home() / ".roshim_cache"))

# ─── Dev-loop flags ─────────────────────────────────────────────────
SKIP_LLM = os.getenv("ROSHIM_SKIP_LLM") == "1"
SKIP_SCRAPE = os.getenv("ROSHIM_SKIP_SCRAPE") == "1"
FAKE_SEARCH_PATH = os.getenv("ROSHIM_FAKE_SEARCH")  # path to fixture JSON or None

# ─── Web server limits ──────────────────────────────────────────────
# Defense against financial DoS on OpenRouter if the server is ever
# exposed beyond 127.0.0.1. Process-local; resets on restart.
WEB_MAX_CONCURRENT_JOBS = int(os.getenv("ROSHIM_WEB_MAX_CONCURRENT", "3"))
WEB_MAX_BACKLOG = int(os.getenv("ROSHIM_WEB_MAX_BACKLOG", "6"))    # active + queued
WEB_COST_CAP_USD = float(os.getenv("ROSHIM_WEB_COST_CAP_USD", "5.0"))  # per process lifetime
WEB_JOB_TTL_SECONDS = int(os.getenv("ROSHIM_WEB_JOB_TTL", "1800"))  # 30 min
WEB_JOB_SWEEP_SECONDS = int(os.getenv("ROSHIM_WEB_JOB_SWEEP", "60"))
