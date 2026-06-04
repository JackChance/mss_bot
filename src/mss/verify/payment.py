"""Match a payment against a payout request.

Two routes:
* **vault**    — read faction news/funds with the officer key (faction-wide).
* **personal** — read the paying admin's personal money-send log (scoped key).

Both reduce to: an outgoing transfer to ``recipient_id`` for ``amount`` after the
"sent" time. Vault news rows are free text, so we also accept a recipient+amount
parse from the news body.
"""

from __future__ import annotations

import re
from typing import Any

from ..torn.client import LogEntry
from .common import VerifyOutcome, extract_amount, extract_id, resolve_candidates

_NEWS_AMOUNT_RE = re.compile(r"\$([0-9,]+)")
_NEWS_USER_RE = re.compile(r"XID=(\d+)")


def match_personal_payment(
    entries: list[LogEntry], *, recipient_id: int, amount: int, after_ts: int
) -> VerifyOutcome:
    candidates: list[tuple[str, dict]] = []
    for entry in entries:
        if entry.timestamp < after_ts:
            continue
        if extract_id(entry) != recipient_id:
            continue
        if extract_amount(entry) != amount:
            continue
        candidates.append((entry.id, _proof(recipient_id, amount, entry.timestamp)))
    return resolve_candidates(
        candidates,
        no_match_msg=f"No personal payment of ${amount:,} to user {recipient_id} found.",
        ambiguous_label=f"payment to user {recipient_id}",
    )


def match_vault_payment(
    news: list[dict[str, Any]], *, recipient_id: int, amount: int, after_ts: int
) -> VerifyOutcome:
    candidates: list[tuple[str, dict]] = []
    for row in news:
        ts = _as_int(row.get("timestamp") or row.get("time"))
        if ts is None or ts < after_ts:
            continue
        text = str(row.get("news") or row.get("text") or "")
        users = {int(u) for u in _NEWS_USER_RE.findall(text)}
        if recipient_id not in users:
            continue
        amounts = {int(a.replace(",", "")) for a in _NEWS_AMOUNT_RE.findall(text)}
        if amount not in amounts:
            continue
        news_id = str(row.get("id") or ts)
        candidates.append((news_id, _proof(recipient_id, amount, ts)))
    return resolve_candidates(
        candidates,
        no_match_msg=f"No vault payment of ${amount:,} to user {recipient_id} found.",
        ambiguous_label=f"vault payment to user {recipient_id}",
    )


def _proof(recipient_id: int, amount: int, ts: int) -> dict[str, Any]:
    return {"type": "payment", "recipient_id": recipient_id, "amount": amount, "timestamp": ts}


def _as_int(value: Any) -> int | None:
    try:
        return int(value) if value is not None else None
    except (TypeError, ValueError):
        return None
