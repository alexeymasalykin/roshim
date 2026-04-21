"""End-to-end smoke test on live APIs. Skipped without keys."""
import os
from pathlib import Path

import pytest

from src.pipeline import Pipeline
from src.report import ReportGenerator


_EXPECTED_KEYWORDS = [
    "химпром",               # mandatory — ПАО Химпром / Волжская перекись
    "русский торговый",      # Русский Торговый Холдинг
    "лега",                  # ООО Лега
    "девелопмент",           # Девелопмент Групп
    "техплант",              # Техплант (ХИТ)
    "инновация",             # Инновация (Воронеж)
]


@pytest.mark.asyncio
@pytest.mark.skipif(
    not (os.getenv("OPENROUTER_API_KEY")
         and os.getenv("YC_API_KEY")
         and os.getenv("YC_FOLDER_ID")),
    reason="live API keys required (OPENROUTER_API_KEY, YC_API_KEY, YC_FOLDER_ID)",
)
async def test_h2o2_calibration(tmp_path: Path):
    """Error budget: ≥4 of 6 expected companies, Химпром mandatory."""
    pipeline = Pipeline()
    companies, ctx = await pipeline.run("Перекись водорода техническая 60%")

    names_blob = " ".join(c.name.lower() for c in companies)

    # Hard requirement
    assert "химпром" in names_blob, (
        f"Mandatory match missing: ПАО Химпром. Names: {names_blob[:400]}"
    )

    # Error budget — spec §1 & §14: ≥4 of 6
    matched = [kw for kw in _EXPECTED_KEYWORDS if kw in names_blob]
    assert len(matched) >= 4, (
        f"Error budget breached: matched {len(matched)}/6 expected "
        f"({matched}). See debug_{ctx.trace_id}.json for rejected items."
    )

    # Save artifacts for manual inspection
    out = tmp_path / "smoke_output.xlsx"
    ReportGenerator().write(companies, ctx, out)
    print(f"\nSmoke output → {out}")
    print(f"Matched {len(matched)}/6 expected: {matched}")
    print(f"Found {len(companies)} companies total:")
    for c in companies:
        print(f"  [{c.confidence:.2f}] {c.name} ({c.type}) — {c.website}")
