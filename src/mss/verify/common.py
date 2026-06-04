"""Shared types and helpers for action matchers.

Matchers are **pure** functions over already-fetched data so they can be unit
tested with recorded fixtures and no network. They return a :class:`VerifyOutcome`
with one of three statuses:

* ``PASS``    — exactly one log/attack row matched; safe to release value.
* ``REVIEW``  — ambiguous (multiple plausible matches); a human should decide.
* ``PENDING`` — nothing matched yet (the engine may retry for log-propagation lag,
                then downgrade to ``FAIL``).
"""

from __future__ import annotations

import enum
from dataclasses import dataclass, field
from typing import Any

from ..torn.client import LogEntry


class VerifyStatus(str, enum.Enum):
    PASS = "pass"
    REVIEW = "review"
    PENDING = "pending"
    FAIL = "fail"
    ERROR = "error"


@dataclass(slots=True)
class VerifyOutcome:
    status: VerifyStatus
    message: str
    matched_id: str | None = None
    proof: dict[str, Any] = field(default_factory=dict)

    @property
    def is_pass(self) -> bool:
        return self.status is VerifyStatus.PASS


# Candidate field names that hold the "other party" Torn id, per action shape.
TARGET_ID_FIELDS = ("user", "user_id", "target", "defender", "receiver", "recipient", "id")
AMOUNT_FIELDS = ("cost_total", "cost", "amount", "money", "money_amount", "total")


def extract_id(entry: LogEntry, *extra: str) -> int | None:
    value = entry.get_any(*extra, *TARGET_ID_FIELDS)
    try:
        return int(value) if value is not None else None
    except (TypeError, ValueError):
        return None


def extract_amount(entry: LogEntry, *extra: str) -> int | None:
    value = entry.get_any(*extra, *AMOUNT_FIELDS)
    try:
        return int(value) if value is not None else None
    except (TypeError, ValueError):
        return None


def resolve_candidates(
    candidates: list[tuple[str, dict[str, Any]]], no_match_msg: str, ambiguous_label: str
) -> VerifyOutcome:
    """Turn a list of ``(matched_id, proof)`` candidates into an outcome.

    0 → PENDING, 1 → PASS, >1 → REVIEW (picks the latest as the displayed proof).
    """
    if not candidates:
        return VerifyOutcome(VerifyStatus.PENDING, no_match_msg)
    if len(candidates) == 1:
        matched_id, proof = candidates[0]
        return VerifyOutcome(VerifyStatus.PASS, "Match confirmed.", matched_id, proof)
    matched_id, proof = candidates[-1]
    return VerifyOutcome(
        VerifyStatus.REVIEW,
        f"{len(candidates)} possible matches for {ambiguous_label}; needs admin review.",
        matched_id,
        proof,
    )
