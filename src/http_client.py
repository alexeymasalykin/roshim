"""Lazy singleton async HTTP client with realistic UA and connection pool.

Created inside event loop — module-level httpx.AsyncClient breaks on some setups.
"""
from __future__ import annotations

import logging
from typing import Protocol

import httpx

from src import settings

logger = logging.getLogger(__name__)

_client: httpx.AsyncClient | None = None


class HttpClientProtocol(Protocol):
    async def get(self, url: str) -> tuple[int, str]: ...


async def get_http_client() -> httpx.AsyncClient:
    """Lazy singleton. Safe to call from multiple coroutines."""
    global _client
    if _client is None:
        _client = httpx.AsyncClient(
            timeout=httpx.Timeout(settings.HTTP_TIMEOUT_S),
            headers={
                "User-Agent": settings.HTTP_USER_AGENT,
                "Accept-Language": settings.HTTP_ACCEPT_LANG,
            },
            follow_redirects=True,
            limits=httpx.Limits(max_connections=20, max_keepalive_connections=5),
        )
    return _client


async def close_http_client() -> None:
    global _client
    if _client is not None:
        await _client.aclose()
        _client = None


class HttpxClient:
    """Adapter wrapping the singleton into HttpClientProtocol."""

    async def get(self, url: str) -> tuple[int, str]:
        client = await get_http_client()
        try:
            r = await client.get(url)
            return r.status_code, r.text
        except httpx.HTTPError as exc:
            logger.warning("http get failed %s: %s", url, exc)
            return 0, ""
