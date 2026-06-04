"""Runtime resolution of Torn log *category* / *type* ids by name.

Torn assigns the integer ids for log categories/types and can change them, so we
never hardcode magic numbers. At startup (or first use) we fetch the id→name maps
from ``torn/logcategories`` and ``torn/logtypes`` and look ids up by name
substring. Results are cached for the process lifetime.
"""

from __future__ import annotations

from typing import Any

from .client import TornClient


class LogTypeRegistry:
    """Caches Torn's log category/type id↔name maps and resolves by name."""

    def __init__(self) -> None:
        self._categories: dict[int, str] = {}
        self._types: dict[int, str] = {}
        self._loaded = False

    async def ensure_loaded(self, client: TornClient, key: str) -> None:
        if self._loaded:
            return
        self._categories = _flatten_name_map(await client.log_categories(key), "logcategories")
        self._types = _flatten_name_map(await client.log_types(key), "logtypes")
        self._loaded = True

    def category_ids(self, *name_hints: str) -> list[int]:
        """All category ids whose name contains any of the hints (case-insensitive)."""
        return _ids_matching(self._categories, name_hints)

    def type_ids(self, *name_hints: str) -> list[int]:
        """All log-type ids whose name contains any of the hints (case-insensitive)."""
        return _ids_matching(self._types, name_hints)


def _ids_matching(id_to_name: dict[int, str], hints: tuple[str, ...]) -> list[int]:
    lowered = [h.lower() for h in hints]
    return sorted(
        cid for cid, name in id_to_name.items() if any(h in name.lower() for h in lowered)
    )


def _flatten_name_map(payload: dict[str, Any], *outer_keys: str) -> dict[int, str]:
    """Normalize ``{"logtypes": {"<id>": "<name>"}}`` (or already-flat) into id→name."""
    raw: Any = payload
    for key in outer_keys:
        if isinstance(raw, dict) and key in raw:
            raw = raw[key]
            break
    out: dict[int, str] = {}
    if isinstance(raw, dict):
        for cid, name in raw.items():
            try:
                out[int(cid)] = name if isinstance(name, str) else str(name.get("title", name))
            except (TypeError, ValueError):
                continue
    return out
