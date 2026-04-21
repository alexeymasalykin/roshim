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


# Temporary inline types until src/models.py is written (Task 6).
# Remove this block after Task 6 and import from src.models instead.
from collections import defaultdict
from dataclasses import dataclass, field


@dataclass
class _StubExtraction:
    source_url: str
    name_raw: str
    inn: str | None = None
    company_type: str = "unknown"
    confidence: float = 0.0
    reasoning: str = ""
    phones: list[str] = field(default_factory=list)
    emails: list[str] = field(default_factory=list)
    city: str | None = None
    address: str | None = None

    @property
    def name_normalized(self) -> str:
        return normalize_name(self.name_raw)


def _identity_key(e: "_StubExtraction") -> str:
    return e.inn if e.inn else e.name_normalized


def merge_by_identity(extractions: list["_StubExtraction"]) -> list["_StubExtraction"]:
    """Group by ИНН → name_normalized, union contacts, max confidence, sort desc."""
    groups: dict[str, list[_StubExtraction]] = defaultdict(list)
    for e in extractions:
        key = _identity_key(e)
        if key:
            groups[key].append(e)

    merged: list[_StubExtraction] = []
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

        merged.append(_StubExtraction(
            source_url=best.source_url,
            name_raw=best.name_raw,
            inn=best.inn,
            company_type=best.company_type,
            confidence=best.confidence,
            reasoning=best.reasoning,
            phones=phones,
            emails=emails,
            city=city,
            address=address,
        ))

    merged.sort(key=lambda m: m.confidence, reverse=True)
    return merged
