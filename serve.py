"""Web entrypoint: `python serve.py` → http://127.0.0.1:8000

Env:
    ROSHIM_HOST       (default 127.0.0.1)
    ROSHIM_PORT       (default 8000)
    ROSHIM_ROOT_PATH  (default "")   — prefix when behind reverse proxy, e.g. /roshim
    ROSHIM_RELOAD=1                  — dev reload

The pipeline itself reads its usual env (.env): OPENROUTER_API_KEY, YC_*.
"""
from __future__ import annotations

import logging
import os
import sys

import uvicorn

from src.web.app import create_app


def main() -> int:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )
    # Quiet noisy libs — same pattern as main.py
    for n in ("httpx", "openai", "httpcore"):
        logging.getLogger(n).setLevel(logging.WARNING)

    host = os.getenv("ROSHIM_HOST", "127.0.0.1")
    port = int(os.getenv("ROSHIM_PORT", "8000"))
    root_path = os.getenv("ROSHIM_ROOT_PATH", "").rstrip("/")
    reload = os.getenv("ROSHIM_RELOAD") == "1"

    if reload:
        # uvicorn reload requires an import string, not a live app instance
        uvicorn.run(
            "src.web.app:create_app",
            host=host, port=port, root_path=root_path,
            reload=True, factory=True,
        )
    else:
        uvicorn.run(create_app(), host=host, port=port, root_path=root_path)
    return 0


if __name__ == "__main__":
    sys.exit(main())
