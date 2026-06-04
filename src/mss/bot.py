"""Bot bootstrap: wires settings, DB, Torn client, and the verification engine,
loads cogs, and exposes shared helpers used by cogs/views."""

from __future__ import annotations

import asyncio
import logging

import discord
from discord.ext import commands
from sqlalchemy.ext.asyncio import AsyncSession

from .config import Settings, get_settings
from .db import init_db, make_engine, make_sessionmaker
from .models import RegisteredKey, ServiceRequest
from .torn.client import TornClient
from .torn.crypto import KeyCipher
from .torn.keys import ActionType
from .torn.logtypes import LogTypeRegistry
from .verify import VerificationEngine, VerifyOutcome, VerifyStatus

log = logging.getLogger("mss")

INITIAL_COGS = (
    "mss.discord_ui.keys_cog",
    "mss.discord_ui.requests",
    "mss.discord_ui.payouts",
)


class MSSBot(commands.Bot):
    def __init__(self, settings: Settings) -> None:
        intents = discord.Intents.default()
        super().__init__(command_prefix="!mss ", intents=intents)
        self.settings = settings
        self.cipher = KeyCipher(settings.key_encryption_secret)
        self.torn = TornClient(per_minute=settings.rate_limit_per_minute)
        self.engine = VerificationEngine(
            self.torn,
            settings.officer_api_key,
            retries=settings.verify_retries,
            retry_delay=settings.verify_retry_delay_seconds,
        )
        self.registry = LogTypeRegistry()
        self._db_engine = make_engine(settings.database_url)
        self.session_factory = make_sessionmaker(self._db_engine)

    # --- lifecycle --------------------------------------------------------

    async def setup_hook(self) -> None:
        await init_db(self._db_engine)
        from .discord_ui.views import register_persistent_views

        register_persistent_views(self)
        for cog in INITIAL_COGS:
            await self.load_extension(cog)
        guild = discord.Object(id=self.settings.guild_id)
        self.tree.copy_global_to(guild=guild)
        await self.tree.sync(guild=guild)
        log.info("Commands synced to guild %s", self.settings.guild_id)

    async def close(self) -> None:
        await self.torn.aclose()
        await super().close()

    # --- shared helpers ---------------------------------------------------

    async def resolve_worker_key(self, session: AsyncSession, discord_id: int) -> str | None:
        from sqlalchemy import select

        row = (
            await session.execute(
                select(RegisteredKey).where(RegisteredKey.discord_id == discord_id)
            )
        ).scalar_one_or_none()
        return self.cipher.decrypt(row.encrypted_key) if row else None

    async def verify_request(
        self, session: AsyncSession, req: ServiceRequest
    ) -> VerifyOutcome:
        """Dispatch a service request to the correct authoritative verification."""
        after = req.claimed_epoch or 0
        if req.action is ActionType.ATTACK:
            if req.worker_torn_id is None:
                return VerifyOutcome(VerifyStatus.ERROR, "Worker Torn ID unknown for attack check.")
            return await self.engine.verify_attack(
                attacker_torn_id=req.worker_torn_id, target_id=req.target_torn_id, after_ts=after
            )

        # bounty / revive need the worker's scoped key
        if req.worker_discord_id is None:
            return VerifyOutcome(VerifyStatus.ERROR, "No worker claimed this request yet.")
        worker_key = await self.resolve_worker_key(session, req.worker_discord_id)
        if worker_key is None:
            return VerifyOutcome(
                VerifyStatus.ERROR,
                "Worker has no registered API key. Ask them to run `/register-key`.",
            )
        if req.action is ActionType.BOUNTY:
            return await self.engine.verify_bounty(
                worker_key, target_id=req.target_torn_id, amount=req.amount, after_ts=after
            )
        if req.action is ActionType.REVIVE:
            return await self.engine.verify_revive(
                worker_key, target_id=req.target_torn_id, after_ts=after
            )
        return VerifyOutcome(VerifyStatus.ERROR, f"Unsupported action: {req.action}")


async def _run() -> None:
    logging.basicConfig(level=logging.INFO)
    settings = get_settings()
    bot = MSSBot(settings)
    async with bot:
        await bot.start(settings.discord_token)


def main() -> None:
    asyncio.run(_run())


if __name__ == "__main__":
    main()
