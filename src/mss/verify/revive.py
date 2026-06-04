"""Match a revive against a request (worker's personal log)."""

from __future__ import annotations

from ..torn.client import LogEntry
from .common import VerifyOutcome, extract_id, resolve_candidates


def match_revive(entries: list[LogEntry], *, target_id: int, after_ts: int) -> VerifyOutcome:
    """A revive is confirmed if the worker's log shows a revive *of* ``target_id``
    after the claim time. Revives have no amount to match on."""
    candidates: list[tuple[str, dict]] = []
    for entry in entries:
        if entry.timestamp < after_ts:
            continue
        if extract_id(entry, "reviver_target", "revived") != target_id:
            continue
        # Only count successful revives if the payload distinguishes outcome.
        result = entry.get_any("result", "success", "outcome")
        if isinstance(result, str) and result.lower() in {"failure", "failed", "miss"}:
            continue
        candidates.append(
            (
                entry.id,
                {
                    "type": "revive",
                    "target_id": target_id,
                    "timestamp": entry.timestamp,
                    "title": entry.title,
                },
            )
        )
    return resolve_candidates(
        candidates,
        no_match_msg=f"No revive of user {target_id} found after the claim time.",
        ambiguous_label=f"revive of user {target_id}",
    )
