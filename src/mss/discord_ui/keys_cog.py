"""`/register-key` and `/revoke-key` — worker API key onboarding."""

from __future__ import annotations

from typing import TYPE_CHECKING

import discord
from discord import app_commands
from discord.ext import commands
from sqlalchemy import delete, select

from ..models import RegisteredKey
from ..torn.client import TornAPIError
from ..torn.keys import ActionType, build_key_creation_url, worker_categories_for

if TYPE_CHECKING:
    from ..bot import MSSBot

# Actions whose verification reads the worker's personal log (so they need a key).
_WORKER_KEY_ACTIONS = [ActionType.BOUNTY, ActionType.REVIVE, ActionType.PAYMENT]


class KeysCog(commands.Cog):
    def __init__(self, bot: "MSSBot") -> None:
        self.bot = bot

    @app_commands.command(name="register-key", description="Register your scoped Torn API key for verification.")
    @app_commands.describe(api_key="Paste your Torn API key here. Omit to get a pre-scoped creation link first.")
    async def register_key(self, interaction: discord.Interaction, api_key: str | None = None) -> None:
        if api_key is None:
            url = await self._scoped_url()
            await interaction.response.send_message(
                "1. Create a **custom** key scoped to your logs with this link:\n"
                f"{url}\n"
                "2. Then run `/register-key` again and paste the key.\n"
                "_The key only exposes the bounty/revive/money log categories — nothing else._",
                ephemeral=True,
            )
            return

        await interaction.response.defer(ephemeral=True, thinking=True)
        try:
            basic = await self.bot.torn.user_basic(api_key)
        except TornAPIError as exc:
            await interaction.followup.send(f"That key didn't work: {exc}", ephemeral=True)
            return
        torn_id = basic.get("player_id") or basic.get("id")

        encrypted = self.bot.cipher.encrypt(api_key)
        async with self.bot.session_factory() as session:
            existing = (
                await session.execute(
                    select(RegisteredKey).where(RegisteredKey.discord_id == interaction.user.id)
                )
            ).scalar_one_or_none()
            if existing:
                existing.encrypted_key = encrypted
                existing.torn_id = torn_id
            else:
                session.add(
                    RegisteredKey(
                        discord_id=interaction.user.id, torn_id=torn_id, encrypted_key=encrypted
                    )
                )
            await session.commit()
        await interaction.followup.send(
            f"Key registered for Torn ID **{torn_id}**. Stored encrypted. "
            "Use `/revoke-key` anytime (and delete it in Torn preferences).",
            ephemeral=True,
        )

    @app_commands.command(name="revoke-key", description="Remove your registered Torn API key from the bot.")
    async def revoke_key(self, interaction: discord.Interaction) -> None:
        async with self.bot.session_factory() as session:
            result = await session.execute(
                delete(RegisteredKey).where(RegisteredKey.discord_id == interaction.user.id)
            )
            await session.commit()
        removed = result.rowcount or 0
        msg = (
            "Removed your key from the bot. **Also delete it in Torn → Preferences → API** to fully revoke."
            if removed
            else "You had no key registered."
        )
        await interaction.response.send_message(msg, ephemeral=True)

    async def _scoped_url(self) -> str:
        """Resolve the relevant log category ids (best-effort) and build the URL."""
        category_ids: list[int] = []
        try:
            await self.bot.registry.ensure_loaded(self.bot.torn, self.bot.settings.officer_api_key)
            hints = worker_categories_for(_WORKER_KEY_ACTIONS)
            category_ids = self.bot.registry.category_ids(*hints)
        except TornAPIError:
            category_ids = []  # fall back to log-only scoping
        return build_key_creation_url(log_category_ids=category_ids or None)


async def setup(bot: "MSSBot") -> None:
    await bot.add_cog(KeysCog(bot))
