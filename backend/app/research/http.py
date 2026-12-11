"""Shared HTTP helper for external scientific APIs: rate limiting, retries, TTL cache."""

from __future__ import annotations

import logging
import threading
import time
from typing import Any

import httpx

from app.core.config import get_settings
from app.core.exceptions import ExternalAPIError

logger = logging.getLogger(__name__)

USER_AGENT = "medical-ai-assistant/1.0 (research prototype)"
_CACHE_TTL_SECONDS = 3600
_CACHE_MAX = 512


class RateLimitedClient:
    """Minimal polite client: min interval between calls, retries, response cache."""

    def __init__(self, min_interval_s: float) -> None:
        self.min_interval_s = min_interval_s
        self._lock = threading.Lock()
        self._last_call = 0.0
        self._cache: dict[str, tuple[float, httpx.Response]] = {}

    def _wait_turn(self) -> None:
        with self._lock:
            delay = self.min_interval_s - (time.monotonic() - self._last_call)
            if delay > 0:
                time.sleep(delay)
            self._last_call = time.monotonic()

    def get(self, url: str, params: dict[str, Any], retries: int = 2, timeout: float | None = None) -> httpx.Response:
        key = url + "?" + "&".join(f"{k}={v}" for k, v in sorted(params.items()))
        cached = self._cache.get(key)
        if cached and time.monotonic() - cached[0] < _CACHE_TTL_SECONDS:
            return cached[1]

        timeout = timeout or get_settings().external_api_timeout_seconds
        last_exc: Exception | None = None
        for attempt in range(retries + 1):
            self._wait_turn()
            try:
                resp = httpx.get(url, params=params, timeout=timeout, headers={"User-Agent": USER_AGENT})
                if resp.status_code in (429, 500, 502, 503, 504):
                    raise httpx.HTTPStatusError(f"HTTP {resp.status_code}", request=resp.request, response=resp)
                resp.raise_for_status()
                if len(self._cache) >= _CACHE_MAX:
                    self._cache.pop(next(iter(self._cache)))
                self._cache[key] = (time.monotonic(), resp)
                return resp
            except (httpx.HTTPError,) as exc:
                last_exc = exc
                status = getattr(getattr(exc, "response", None), "status_code", None)
                if status is not None and status < 500 and status != 429:
                    break  # client error: retrying will not help
                logger.warning("External API call failed (attempt %s): %s %s", attempt + 1, url, exc)
                time.sleep(1.5 * (attempt + 1))
        raise ExternalAPIError(f"External API request failed: {url} ({last_exc})")
