"""Orchestrates fetch + match with retry for log-propagation lag.

The engine owns the Torn client and the officer key. Each ``verify_*`` method
fetches the authoritative data for an action and runs the matching pure function,
retrying while the result is ``PENDING`` (the action may not have hit the log yet)
before finally downgrading to ``FAIL``.
"""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable

from ..torn.client import TornAPIError, TornClient
from . import attack, bounty, payment, revive
from .common import VerifyOutcome, VerifyStatus

__all__ = ["VerificationEngine", "VerifyOutcome", "VerifyStatus"]


class VerificationEngine:
    def __init__(
        self,
        client: TornClient,
        officer_key: str,
        *,
        retries: int = 4,
        retry_delay: float = 12.0,
    ) -> None:
        self._client = client
        self._officer_key = officer_key
        self._retries = retries
        self._retry_delay = retry_delay

    async def _with_retry(self, attempt: Callable[[], Awaitable[VerifyOutcome]]) -> VerifyOutcome:
        last: VerifyOutcome | None = None
        for i in range(self._retries + 1):
            try:
                outcome = await attempt()
            except TornAPIError as exc:
                return VerifyOutcome(VerifyStatus.ERROR, f"Torn API error: {exc}")
            if outcome.status is not VerifyStatus.PENDING:
                return outcome
            last = outcome
            if i < self._retries:
                await asyncio.sleep(self._retry_delay)
        return VerifyOutcome(
            VerifyStatus.FAIL,
            (last.message if last else "No matching action found.")
            + " (exhausted retries — action may not have happened)",
        )

    # --- Worker-sourced (personal log, scoped worker key) -----------------

    async def verify_bounty(
        self, worker_key: str, *, target_id: int, amount: int | None, after_ts: int
    ) -> VerifyOutcome:
        async def attempt() -> VerifyOutcome:
            entries = await self._client.user_log(worker_key, from_ts=after_ts)
            return bounty.match_bounty(entries, target_id=target_id, amount=amount, after_ts=after_ts)

        return await self._with_retry(attempt)

    async def verify_revive(
        self, worker_key: str, *, target_id: int, after_ts: int
    ) -> VerifyOutcome:
        async def attempt() -> VerifyOutcome:
            entries = await self._client.user_log(worker_key, from_ts=after_ts)
            return revive.match_revive(entries, target_id=target_id, after_ts=after_ts)

        return await self._with_retry(attempt)

    # --- Faction-sourced (officer key, no worker key needed) --------------

    async def verify_attack(
        self, *, attacker_torn_id: int, target_id: int, after_ts: int
    ) -> VerifyOutcome:
        async def attempt() -> VerifyOutcome:
            attacks = await self._client.faction_attacks(self._officer_key, from_ts=after_ts)
            return attack.match_attack(
                attacks, attacker_id=attacker_torn_id, target_id=target_id, after_ts=after_ts
            )

        return await self._with_retry(attempt)

    async def verify_payment_vault(
        self, *, recipient_id: int, amount: int, after_ts: int
    ) -> VerifyOutcome:
        async def attempt() -> VerifyOutcome:
            news = await self._client.faction_news(
                self._officer_key, category="funds", from_ts=after_ts
            )
            return payment.match_vault_payment(
                news, recipient_id=recipient_id, amount=amount, after_ts=after_ts
            )

        return await self._with_retry(attempt)

    async def verify_payment_personal(
        self, payer_key: str, *, recipient_id: int, amount: int, after_ts: int
    ) -> VerifyOutcome:
        async def attempt() -> VerifyOutcome:
            entries = await self._client.user_log(payer_key, from_ts=after_ts)
            return payment.match_personal_payment(
                entries, recipient_id=recipient_id, amount=amount, after_ts=after_ts
            )

        return await self._with_retry(attempt)
