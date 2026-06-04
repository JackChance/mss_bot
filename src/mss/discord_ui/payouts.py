"""`/payout` — worker requests payment; admin confirms with a button after paying."""

from __future__ import annotations

from typing import TYPE_CHECKING

import discord
from discord import app_commands
from discord.ext import commands
from sqlalchemy import select

from ..models import PayoutRequest, RegisteredKey
from . import embeds
from .views import payout_view

if TYPE_CHECKING:
    from ..bot import MSSBot


class PayoutsCog(commands.Cog):
    def __init__(self, bot: "MSSBot") -> None:
        self.bot = bot

    @app_commands.command(name="payout", description="Request a payment for completed work.")
    @app_commands.describe(
        amount="Amount in $ you are owed",
        route="How the admin will pay you",
    )
    @app_commands.choices(
        route=[
            app_commands.Choice(name="Faction vault (officer key verifies)", value="vault"),
            app_commands.Choice(name="Admin personal wallet", value="personal"),
        ]
    )
    async def payout(
        self,
        interaction: discord.Interaction,
        amount: int,
        route: app_commands.Choice[str] | None = None,
    ) -> None:
        async with self.bot.session_factory() as session:
            key_row = (
                await session.execute(
                    select(RegisteredKey).where(RegisteredKey.discord_id == interaction.user.id)
                )
            ).scalar_one_or_none()
            if key_row is None or key_row.torn_id is None:
                await interaction.response.send_message(
                    "Register your key first with `/register-key` so we know your Torn ID.",
                    ephemeral=True,
                )
                return
            payout = PayoutRequest(
                worker_discord_id=interaction.user.id,
                worker_torn_id=key_row.torn_id,
                amount=amount,
                route=(route.value if route else "vault"),
                channel_id=interaction.channel_id,
            )
            session.add(payout)
            await session.commit()
            await session.refresh(payout)

        await interaction.response.send_message(
            content=(
                f"<@&{self.bot.settings.admin_role_id}> payout requested. "
                "Pay in Torn, then press **Confirm sent** to auto-verify."
            ),
            embed=embeds.payout_embed(payout),
            view=payout_view(payout.id),
        )


async def setup(bot: "MSSBot") -> None:
    await bot.add_cog(PayoutsCog(bot))
