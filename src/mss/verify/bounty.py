"""Match a bounty-placement against a request (worker's personal log)."""

from __future__ import annotations

from ..torn.client import LogEntry
from .common import VerifyOutcome, extract_amount, extract_id, resolve_candidates


def match_bounty(
    entries: list[LogEntry], *, target_id: int, amount: int | None, after_ts: int
) -> VerifyOutcome:
    """A bounty is confirmed if the worker's log has a placement on ``target_id``
    after the claim time. If ``amount`` is set it must match exactly."""
    candidates: list[tuple[str, dict]] = []
    for entry in entries:
        if entry.timestamp < after_ts:
            continue
        if extract_id(entry, "bounty_target") != target_id:
            continue
        entry_amount = extract_amount(entry)
        if amount is not None and entry_amount != amount:
            continue
        candidates.append(
            (
                entry.id,
                {
                    "type": "bounty",
                    "target_id": target_id,
                    "amount": entry_amount,
                    "timestamp": entry.timestamp,
                    "title": entry.title,
                },
            )
        )
    return resolve_candidates(
        candidates,
        no_match_msg=f"No bounty placement on user {target_id} found after the claim time.",
        ambiguous_label=f"bounty on user {target_id}",
    )
