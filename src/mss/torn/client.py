"""Async Torn API (v2) client with per-key rate limiting and error handling.

The client is deliberately thin: it issues authenticated GETs, raises a typed
error on Torn's error envelope, and normalizes the user-log response into a flat
list of :class:`LogEntry` regardless of whether Torn returns a dict- or
list-shaped payload (v1 vs v2 have historically differed).
"""

from __future__ import annotations

import asyncio
import time
from collections import deque
from dataclasses import dataclass, field
from typing import Any

import httpx

BASE_URL = "https://api.torn.com/v2"


class TornAPIError(RuntimeError):
    """Raised when Torn returns an error envelope or a transport error occurs."""

    def __init__(self, code: int | None, message: str) -> None:
        self.code = code
        super().__init__(f"Torn API error {code}: {message}" if code else message)


@dataclass(slots=True)
class LogEntry:
    """A single normalized activity-log row."""

    id: str
    log_type: int | None
    category: int | None
    timestamp: int
    title: str
    data: dict[str, Any] = field(default_factory=dict)

    def get_any(self, *keys: str) -> Any:
        """Return the first present value among candidate field names in ``data``.

        Log payload field names vary by log type (and between API versions), so
        matchers ask for a set of plausible names rather than one fixed key.
        """
        for key in keys:
            if key in self.data and self.data[key] is not None:
                return self.data[key]
        return None


class _RateLimiter:
    """Sliding-window limiter. Torn caps ~100 req/min per *user* across all keys;
    we key the window per API key, which maps 1:1 since each user owns one key."""

    def __init__(self, per_minute: int) -> None:
        self._per_minute = per_minute
        self._calls: dict[str, deque[float]] = {}
        self._lock = asyncio.Lock()

    async def acquire(self, key_id: str) -> None:
        async with self._lock:
            now = time.monotonic()
            window = self._calls.setdefault(key_id, deque())
            while window and now - window[0] >= 60.0:
                window.popleft()
            if len(window) >= self._per_minute:
                sleep_for = 60.0 - (now - window[0])
                await asyncio.sleep(max(sleep_for, 0.0))
                return await self.acquire(key_id)
            window.append(now)


class TornClient:
    def __init__(self, per_minute: int = 90, *, client: httpx.AsyncClient | None = None) -> None:
        self._client = client or httpx.AsyncClient(base_url=BASE_URL, timeout=20.0)
        self._owns_client = client is None
        self._limiter = _RateLimiter(per_minute)

    async def aclose(self) -> None:
        if self._owns_client:
            await self._client.aclose()

    async def __aenter__(self) -> "TornClient":
        return self

    async def __aexit__(self, *exc: object) -> None:
        await self.aclose()

    async def _get(self, path: str, key: str, params: dict[str, Any] | None = None) -> dict[str, Any]:
        # Window per *key* so one user's traffic can't starve another's budget.
        await self._limiter.acquire(key[:8])
        headers = {"Authorization": f"ApiKey {key}"}
        clean = {k: v for k, v in (params or {}).items() if v is not None}
        try:
            resp = await self._client.get(path, params=clean, headers=headers)
            resp.raise_for_status()
            payload = resp.json()
        except httpx.HTTPError as exc:  # transport / non-2xx
            raise TornAPIError(None, str(exc)) from exc
        if isinstance(payload, dict) and "error" in payload:
            err = payload["error"]
            raise TornAPIError(err.get("code"), err.get("error", "unknown"))
        return payload

    # --- Endpoint helpers -------------------------------------------------

    async def user_log(
        self,
        key: str,
        *,
        cat: int | None = None,
        log_type: int | None = None,
        from_ts: int | None = None,
        to_ts: int | None = None,
    ) -> list[LogEntry]:
        """Fetch the key owner's activity log, optionally filtered by category/type."""
        payload = await self._get(
            "/user/log",
            key,
            {"cat": cat, "log": log_type, "from": from_ts, "to": to_ts},
        )
        return _normalize_log(payload)

    async def faction_attacks(
        self, key: str, *, from_ts: int | None = None, to_ts: int | None = None
    ) -> list[dict[str, Any]]:
        """Fetch faction attacks (authoritative, faction-wide) with the officer key."""
        payload = await self._get("/faction/attacks", key, {"from": from_ts, "to": to_ts})
        attacks = payload.get("attacks", payload)
        if isinstance(attacks, dict):
            return list(attacks.values())
        return list(attacks) if isinstance(attacks, list) else []

    async def faction_news(
        self, key: str, *, category: str = "funds", from_ts: int | None = None, to_ts: int | None = None
    ) -> list[dict[str, Any]]:
        """Fetch faction news (e.g. ``funds`` for vault movements) with the officer key."""
        payload = await self._get(
            "/faction/news", key, {"cat": category, "from": from_ts, "to": to_ts}
        )
        news = payload.get("news", payload)
        if isinstance(news, dict):
            return list(news.values())
        return list(news) if isinstance(news, list) else []

    async def user_basic(self, key: str) -> dict[str, Any]:
        """Fetch the key owner's basic profile (used to capture their Torn id)."""
        payload = await self._get("/user/basic", key, None)
        return payload.get("basic", payload)

    async def log_types(self, key: str) -> dict[str, Any]:
        """Fetch the id→name map of log types (for runtime resolution)."""
        return await self._get("/torn/logtypes", key, None)

    async def log_categories(self, key: str) -> dict[str, Any]:
        """Fetch the id→name map of log categories (for runtime resolution)."""
        return await self._get("/torn/logcategories", key, None)


def _normalize_log(payload: dict[str, Any]) -> list[LogEntry]:
    """Coerce a user/log payload into a flat ``list[LogEntry]``.

    Accepts both ``{"log": {"<id>": {...}}}`` (v1-style dict) and
    ``{"log": [{...}]}`` (v2-style list) shapes.
    """
    raw = payload.get("log", payload)
    rows: list[tuple[str, dict[str, Any]]]
    if isinstance(raw, dict):
        rows = [(str(k), v) for k, v in raw.items() if isinstance(v, dict)]
    elif isinstance(raw, list):
        rows = [(str(item.get("id", i)), item) for i, item in enumerate(raw) if isinstance(item, dict)]
    else:
        return []

    entries: list[LogEntry] = []
    for entry_id, row in rows:
        entries.append(
            LogEntry(
                id=entry_id,
                log_type=_as_int(row.get("log") or row.get("log_type")),
                category=_as_int(row.get("category") or row.get("cat")),
                timestamp=_as_int(row.get("timestamp")) or 0,
                title=str(row.get("title", "")),
                data=row.get("data") or {},
            )
        )
    return entries


def _as_int(value: Any) -> int | None:
    try:
        return int(value) if value is not None else None
    except (TypeError, ValueError):
        return None
