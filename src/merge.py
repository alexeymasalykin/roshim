"""Pure functions: name normalization and identity-based merge."""
from __future__ import annotations

import re

_OPF_PATTERN = re.compile(
    r"\b(пао|оао|ооо|зао|ао|ип|нпф|фгуп|муп|гуп|нко|"
    r"публичное\s+акционерное\s+общество|"
    r"общество\s+с\s+ограниченной\s+ответственностью|"
    r"llc|ltd|jsc|plc|inc|corp)\b",
    flags=re.IGNORECASE,
)
_QUOTES_PATTERN = re.compile(r"[«»\"'`]")
_WS_PATTERN = re.compile(r"\s+")


def normalize_name(raw: str) -> str:
    """Lowercase, strip ОПФ/quotes, collapse whitespace. Deterministic key for dedup."""
    s = raw.lower().replace("ё", "е")
    s = _QUOTES_PATTERN.sub("", s)
    s = _OPF_PATTERN.sub("", s)
    s = _WS_PATTERN.sub(" ", s).strip(" ,.-")
    return s
