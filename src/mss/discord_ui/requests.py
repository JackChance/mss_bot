"""`/request` and `/approve` — service request creation and admin approval."""

from __future__ import annotations

from typing import TYPE_CHECKING

import discord
from discord import app_commands
from discord.ext import commands

from ..models import RequestStatus, ServiceRequest
from ..torn.keys import ActionType
from . import embeds
from .views import request_view

if TYPE_CHECKING:
    from ..bot import MSSBot


def _is_admin(interaction: discord.Interaction, bot: "MSSBot") -> bool:
    role_ids = {r.id for r in getattr(interaction.user, "roles", [])}
    return bot.settings.admin_role_id in role_ids


class RequestsCog(commands.Cog):
    def __init__(self, bot: "MSSBot") -> None:
        self.bot = bot

    @app_commands.command(name="request", description="Open a new service request.")
    @app_commands.describe(
        action="Type of service",
        target_torn_id="Torn ID the action targets",
        amount="Amount in $ (bounty/payment); leave blank for revive/attack",
    )
    @app_commands.choices(
        action=[
            app_commands.Choice(name="Bounty", value=ActionType.BOUNTY.value),
            app_commands.Choice(name="Revive", value=ActionType.REVIVE.value),
            app_commands.Choice(name="Attack / Hospitalize", value=ActionType.ATTACK.value),
        ]
    )
    async def request(
        self,
        interaction: discord.Interaction,
        action: app_commands.Choice[str],
        target_torn_id: int,
        amount: int | None = None,
    ) -> None:
        async with self.bot.session_factory() as session:
            req = ServiceRequest(
                action=ActionType(action.value),
                status=RequestStatus.OPEN,
                target_torn_id=target_torn_id,
                amount=amount,
                client_discord_id=interaction.user.id,
                channel_id=interaction.channel_id,
            )
            session.add(req)
            await session.commit()
            await session.refresh(req)

        await interaction.response.send_message(
            content=(
                f"Request opened. An admin must collect payment and `/approve {req.id}` "
                "before it can be claimed."
            ),
            embed=embeds.request_embed(req),
            view=request_view(req.id),
        )

    @app_commands.command(name="approve", description="(Admin) Approve a request after collecting payment.")
    async def approve(self, interaction: discord.Interaction, request_id: int) -> None:
        if not _is_admin(interaction, self.bot):
            await interaction.response.send_message("Admins only.", ephemeral=True)
            return
        async with self.bot.session_factory() as session:
            req = await session.get(ServiceRequest, request_id)
            if req is None:
                await interaction.response.send_message("Request not found.", ephemeral=True)
                return
            req.status = RequestStatus.APPROVED
            await session.commit()
            embed = embeds.request_embed(req)
        await interaction.response.send_message(
            content=f"Request #{request_id} approved — workers can now claim it.",
            embed=embed,
            view=request_view(request_id),
        )


async def setup(bot: "MSSBot") -> None:
    await bot.add_cog(RequestsCog(bot))
