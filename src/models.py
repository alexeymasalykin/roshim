"""Pydantic data models. Single source of truth for all contracts."""
from __future__ import annotations

from enum import StrEnum

from pydantic import BaseModel, Field, field_validator


class CompanyType(StrEnum):
    MANUFACTURER = "manufacturer"
    DISTRIBUTOR  = "distributor"
    TRADER       = "trader"
    IMPORTER     = "importer"
    UNKNOWN      = "unknown"


class ParsedQuery(BaseModel):
    raw: str
    substance: str
    grade: str | None = None
    concentration: str | None = None
    volume: str | None = None
    synonyms: list[str] = []
    search_queries: list[str]


class SearchResult(BaseModel):
    url: str
    domain: str
    title: str
    snippet: str
    position: int
    query_index: int = 0


class PrefilterHints(BaseModel):
    phones: list[str] = []
    emails: list[str] = []
    inns: list[str] = []


class ScrapedPage(BaseModel):
    url: str
    domain: str
    is_aggregator: bool = False
    status_code: int | None = None
    title: str | None = None
    text: str = ""
    html_footer: str = ""
    prefilter_hints: PrefilterHints = PrefilterHints()
    error: str | None = None


class CompanyExtraction(BaseModel):
    source_url: str
    name_raw: str
    inn: str | None = None
    company_type: CompanyType = CompanyType.UNKNOWN
    sells_target_product: bool = False
    confidence: float = Field(ge=0.0, le=1.0)
    reasoning: str
    phones: list[str] = []
    emails: list[str] = []
    city: str | None = None
    address: str | None = None

    @property
    def name_normalized(self) -> str:
        from src.merge import normalize_name
        return normalize_name(self.name_raw)


class Company(BaseModel):
    name: str
    type: CompanyType
    website: str
    inn: str | None = None
    phones: list[str] = []
    emails: list[str] = []
    city: str | None = None
    address: str | None = None
    confidence: float
    reasoning: str
    source_urls: list[str] = []

    @field_validator("website")
    @classmethod
    def _http_only(cls, v: str) -> str:
        """Website must be empty string or http(s) — blocks javascript:/data:
        URLs from reaching the <a href> rendered in the UI."""
        if v == "" or v.startswith(("http://", "https://")):
            return v
        raise ValueError("website must be http:// or https:// (got non-http scheme)")


# ─── Observability ────────────────────────────────────────────────

class StageStats(BaseModel):
    stage: str
    in_count: int
    out_count: int
    duration_ms: int
    cost_usd: float = 0.0


class RejectedItem(BaseModel):
    stage: str
    identifier: str
    reason: str


class PipelineContext(BaseModel):
    trace_id: str
    query_raw: str
    stages: list[StageStats] = []
    rejected: list[RejectedItem] = []

    def reject(self, stage: str, identifier: str, reason: str) -> None:
        self.rejected.append(RejectedItem(stage=stage, identifier=identifier, reason=reason))
