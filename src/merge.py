"""Pure functions: name normalization and identity-based merge."""
from __future__ import annotations

import re
from collections import defaultdict
from urllib.parse import urlparse

from src.models import Company, CompanyExtraction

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


def _identity_key(e: CompanyExtraction) -> str:
    return e.inn if e.inn else e.name_normalized


def _website_from_url(url: str) -> str:
    """Root domain URL: https://example.ru/path → https://example.ru.

    Defensive: restricts scheme to http/https and requires a non-empty netloc.
    Returns "" for anything unexpected (javascript:, data:, file:, empty host).
    Downstream consumers (Company validator, UI) treat "" as "no link"."""
    parsed = urlparse(url)
    scheme = parsed.scheme if parsed.scheme in ("http", "https") else "https"
    if not parsed.netloc:
        return ""
    return f"{scheme}://{parsed.netloc}"


def merge_by_identity(extractions: list[CompanyExtraction]) -> list[Company]:
    """Group by ИНН → name_normalized, union contacts, max confidence, sort desc."""
    groups: dict[str, list[CompanyExtraction]] = defaultdict(list)
    for e in extractions:
        key = _identity_key(e)
        if key:
            groups[key].append(e)

    merged: list[Company] = []
    for group in groups.values():
        best = max(group, key=lambda x: x.confidence)
        phones, emails, urls = [], [], []
        seen_p, seen_e, seen_u = set(), set(), set()
        city = address = None
        for e in group:
            for p in e.phones:
                if p not in seen_p:
                    phones.append(p); seen_p.add(p)
            for em in e.emails:
                if em not in seen_e:
                    emails.append(em); seen_e.add(em)
            if e.source_url not in seen_u:
                urls.append(e.source_url); seen_u.add(e.source_url)
            city = city or e.city
            address = address or e.address

        merged.append(Company(
            name=best.name_raw,
            type=best.company_type,
            website=_website_from_url(best.source_url),
            inn=best.inn,
            phones=phones,
            emails=emails,
            city=city,
            address=address,
            confidence=best.confidence,
            reasoning=best.reasoning,
            source_urls=urls,
        ))

    merged.sort(key=lambda m: m.confidence, reverse=True)
    return merged
