"""Match an attack/hospitalization against a request (faction-wide attacks data).

This is the strongest source: read with a single faction-officer key, so no worker
key is needed and the worker cannot influence the data.
"""

from __future__ import annotations

from typing import Any

from .common import VerifyOutcome, resolve_candidates

# Field-name candidates vary across API versions; check several.
_ATTACKER_FIELDS = ("attacker_id", "attacker", "attacker_torn_id")
_DEFENDER_FIELDS = ("defender_id", "defender", "defender_torn_id", "target_id")
_END_TS_FIELDS = ("ended", "timestamp_ended", "ended_at", "timestamp")
_RESULT_FIELDS = ("result", "respect_result", "status")

# Results that imply the defender was put in hospital.
_HOSPITALIZING = {"hospitalized", "hospitalised", "mugged", "attacked", "arrested"}


def _nested_id(row: dict[str, Any], fields: tuple[str, ...]) -> int | None:
    for field_name in fields:
        if field_name not in row or row[field_name] is None:
            continue
        value = row[field_name]
        if isinstance(value, dict):  # v2 sometimes nests {"id": ..., "name": ...}
            value = value.get("id")
        try:
            return int(value)
        except (TypeError, ValueError):
            continue
    return None


def _first(row: dict[str, Any], fields: tuple[str, ...]) -> Any:
    for field_name in fields:
        if row.get(field_name) is not None:
            return row[field_name]
    return None


def match_attack(
    attacks: list[dict[str, Any]],
    *,
    attacker_id: int,
    target_id: int,
    after_ts: int,
    require_hospitalized: bool = True,
) -> VerifyOutcome:
    candidates: list[tuple[str, dict]] = []
    for row in attacks:
        ended = _first(row, _END_TS_FIELDS)
        try:
            ended_ts = int(ended) if ended is not None else 0
        except (TypeError, ValueError):
            ended_ts = 0
        if ended_ts < after_ts:
            continue
        if _nested_id(row, _ATTACKER_FIELDS) != attacker_id:
            continue
        if _nested_id(row, _DEFENDER_FIELDS) != target_id:
            continue
        result = _first(row, _RESULT_FIELDS)
        if require_hospitalized and isinstance(result, str) and result.lower() not in _HOSPITALIZING:
            continue
        attack_id = str(row.get("id") or row.get("code") or ended_ts)
        candidates.append(
            (
                attack_id,
                {
                    "type": "attack",
                    "attacker_id": attacker_id,
                    "target_id": target_id,
                    "result": result,
                    "timestamp": ended_ts,
                },
            )
        )
    return resolve_candidates(
        candidates,
        no_match_msg=(
            f"No attack by {attacker_id} on {target_id} found after the claim time."
        ),
        ambiguous_label=f"attack on user {target_id}",
    )
