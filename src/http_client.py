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
_client_insecure: httpx.AsyncClient | None = None

_HEADERS = {
    "User-Agent": settings.HTTP_USER_AGENT,
    "Accept-Language": settings.HTTP_ACCEPT_LANG,
}
_LIMITS = httpx.Limits(max_connections=20, max_keepalive_connections=5)
_TIMEOUT = httpx.Timeout(settings.HTTP_TIMEOUT_S)


class HttpClientProtocol(Protocol):
    async def get(self, url: str) -> tuple[int, str]: ...


async def get_http_client() -> httpx.AsyncClient:
    """Lazy singleton. Safe to call from multiple coroutines."""
    global _client
    if _client is None:
        _client = httpx.AsyncClient(
            timeout=_TIMEOUT, headers=_HEADERS, limits=_LIMITS,
            follow_redirects=True,
        )
    return _client


async def get_http_client_insecure() -> httpx.AsyncClient:
    """Fallback client with verify=False — used once on SSL failures.

    MVP trade-off: some corporate chem sites have expired certs. We prefer
    retrieving their HTML over silently skipping them. Accepts MITM risk
    for reading public data; never used for writes or secrets.
    """
    global _client_insecure
    if _client_insecure is None:
        _client_insecure = httpx.AsyncClient(
            timeout=_TIMEOUT, headers=_HEADERS, limits=_LIMITS,
            follow_redirects=True,
            verify=False,
        )
    return _client_insecure


async def close_http_client() -> None:
    global _client, _client_insecure
    if _client is not None:
        await _client.aclose()
        _client = None
    if _client_insecure is not None:
        await _client_insecure.aclose()
        _client_insecure = None


def _is_cert_error(exc: Exception) -> bool:
    msg = str(exc).lower()
    return "certificate" in msg or "ssl" in msg


class HttpxClient:
    """Adapter wrapping the singleton into HttpClientProtocol.

    On SSL certificate failure, retries once with verify=False (expired certs
    on legitimate-but-neglected corporate sites are common in chem B2B).
    """

    async def get(self, url: str) -> tuple[int, str]:
        client = await get_http_client()
        try:
            r = await client.get(url)
            return r.status_code, r.text
        except httpx.ConnectError as exc:
            if _is_cert_error(exc):
                insecure = await get_http_client_insecure()
                try:
                    r = await insecure.get(url)
                    logger.warning("insecure retry (cert issue) %s", url)
                    return r.status_code, r.text
                except httpx.HTTPError as exc2:
                    logger.warning("insecure retry failed %s: %s", url, exc2)
                    return 0, ""
            logger.warning("http connect failed %s: %s", url, exc)
            return 0, ""
        except httpx.HTTPError as exc:
            logger.warning("http get failed %s: %s", url, exc)
            return 0, ""
