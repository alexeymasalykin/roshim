"""CLI entrypoint: python main.py "Перекись водорода техническая 60%"."""
from __future__ import annotations

import argparse
import asyncio
import logging
import re
import sys
from pathlib import Path

from src.pipeline import Pipeline
from src.report import ReportGenerator


def _slug(s: str, limit: int = 30) -> str:
    s = re.sub(r"[^\w\s-]", "", s.lower(), flags=re.UNICODE)
    s = re.sub(r"\s+", "_", s).strip("_")
    return s[:limit] or "query"


async def _main_async(query: str, output_dir: Path) -> int:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )
    # Dampen noisy library logs — pipeline logs our own progress clearly.
    logging.getLogger("httpx").setLevel(logging.WARNING)
    logging.getLogger("openai").setLevel(logging.WARNING)
    logging.getLogger("httpcore").setLevel(logging.WARNING)
    pipeline = Pipeline()
    companies, ctx = await pipeline.run(query)

    out_path = output_dir / f"output_{_slug(query)}.xlsx"
    ReportGenerator().write(companies, ctx, out_path)
    print(f"\n✓ {len(companies)} companies → {out_path}")
    print(f"✓ debug trace → {output_dir}/debug_{ctx.trace_id}.json")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="Chemical supplier search for Russia")
    parser.add_argument("query", help="search query, e.g. 'Перекись водорода техническая 60%%'")
    parser.add_argument("--output-dir", default="examples", help="output directory")
    args = parser.parse_args()
    return asyncio.run(_main_async(args.query, Path(args.output_dir)))


if __name__ == "__main__":
    sys.exit(main())
