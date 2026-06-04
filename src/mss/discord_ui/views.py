"""Persistent button views for claiming/verifying requests and confirming payouts.

Uses ``discord.ui.DynamicItem`` so a single registration handles buttons for any
request id and they keep working across bot restarts (the entity id is encoded in
each button's ``custom_id``).
"""

from __future__ import annotations

import re
from datetime import datetime, timezone
from typing import TYPE_CHECKING

import discord

from ..models import PayoutRequest, PayoutStatus, RequestStatus, ServiceRequest
from ..verify.common import VerifyStatus
from . import embeds

if TYPE_CHECKING:
    from ..bot import MSSBot


def request_view(request_id: int) -> discord.ui.View:
    view = discord.ui.View(timeout=None)
    view.add_item(ClaimButton(request_id))
    view.add_item(VerifyButton(request_id))
    return view


def payout_view(payout_id: int) -> discord.ui.View:
    view = discord.ui.View(timeout=None)
    view.add_item(PayoutSentButton(payout_id))
    return view


def register_persistent_views(bot: "MSSBot") -> None:
    bot.add_dynamic_items(ClaimButton, VerifyButton, PayoutSentButton)


async def _bot(interaction: discord.Interaction) -> "MSSBot":
    return interaction.client  # type: ignore[return-value]


class ClaimButton(discord.ui.DynamicItem[discord.ui.Button], template=r"mss:claim:(?P<id>\d+)"):
    def __init__(self, request_id: int) -> None:
        self.request_id = request_id
        super().__init__(
            discord.ui.Button(
                label="Claim task",
                style=discord.ButtonStyle.primary,
                custom_id=f"mss:claim:{request_id}",
            )
        )

    @classmethod
    async def from_custom_id(cls, interaction, item, match: re.Match[str]):  # type: ignore[override]
        return cls(int(match["id"]))

    async def callback(self, interaction: discord.Interaction) -> None:
        bot = await _bot(interaction)
        async with bot.session_factory() as session:
            req = await session.get(ServiceRequest, self.request_id)
            if req is None:
                await interaction.response.send_message("Request not found.", ephemeral=True)
                return
            if req.status not in (RequestStatus.APPROVED, RequestStatus.OPEN):
                await interaction.response.send_message(
                    f"Can't claim — request is `{req.status.value}`.", ephemeral=True
                )
                return
            key_row_torn_id = await _worker_torn_id(bot, session, interaction.user.id)
            req.worker_discord_id = interaction.user.id
            req.worker_torn_id = key_row_torn_id
            req.claimed_at = datetime.now(timezone.utc)
            req.status = RequestStatus.CLAIMED
            await session.commit()
            await interaction.response.edit_message(embed=embeds.request_embed(req), view=request_view(req.id))
        await interaction.followup.send(
            "Claimed. Do the task in Torn, then press **Verify**.", ephemeral=True
        )


class VerifyButton(discord.ui.DynamicItem[discord.ui.Button], template=r"mss:verify:(?P<id>\d+)"):
    def __init__(self, request_id: int) -> None:
        self.request_id = request_id
        super().__init__(
            discord.ui.Button(
                label="Verify",
                style=discord.ButtonStyle.success,
                custom_id=f"mss:verify:{request_id}",
            )
        )

    @classmethod
    async def from_custom_id(cls, interaction, item, match: re.Match[str]):  # type: ignore[override]
        return cls(int(match["id"]))

    async def callback(self, interaction: discord.Interaction) -> None:
        bot = await _bot(interaction)
        await interaction.response.defer(thinking=True)
        async with bot.session_factory() as session:
            req = await session.get(ServiceRequest, self.request_id)
            if req is None:
                await interaction.followup.send("Request not found.", ephemeral=True)
                return
            outcome = await bot.verify_request(session, req)

            if outcome.status is VerifyStatus.PASS:
                req.status = RequestStatus.VERIFIED
            elif outcome.status is VerifyStatus.REVIEW:
                req.status = RequestStatus.REVIEW
            elif outcome.status in (VerifyStatus.FAIL, VerifyStatus.ERROR):
                req.status = RequestStatus.REVIEW
            else:
                req.status = RequestStatus.PENDING
            req.matched_log_id = outcome.matched_id
            await session.commit()

            proof = embeds.proof_embed(req, outcome)
            await interaction.followup.send(embed=proof)

            if outcome.status is VerifyStatus.PASS:
                await _post_to_log_channel(bot, interaction, proof)
            elif outcome.status in (VerifyStatus.REVIEW, VerifyStatus.FAIL, VerifyStatus.ERROR):
                await interaction.followup.send(
                    f"<@&{bot.settings.admin_role_id}> needs to review request #{req.id}."
                )


class PayoutSentButton(
    discord.ui.DynamicItem[discord.ui.Button], template=r"mss:psent:(?P<id>\d+)"
):
    def __init__(self, payout_id: int) -> None:
        self.payout_id = payout_id
        super().__init__(
            discord.ui.Button(
                label="Confirm sent",
                style=discord.ButtonStyle.success,
                custom_id=f"mss:psent:{payout_id}",
            )
        )

    @classmethod
    async def from_custom_id(cls, interaction, item, match: re.Match[str]):  # type: ignore[override]
        return cls(int(match["id"]))

    async def callback(self, interaction: discord.Interaction) -> None:
        bot = await _bot(interaction)
        if not _is_admin(interaction, bot):
            await interaction.response.send_message("Admins only.", ephemeral=True)
            return
        await interaction.response.defer(thinking=True)
        async with bot.session_factory() as session:
            payout = await session.get(PayoutRequest, self.payout_id)
            if payout is None:
                await interaction.followup.send("Payout not found.", ephemeral=True)
                return
            if payout.sent_at is None:
                payout.sent_at = datetime.now(timezone.utc)
            after = payout.sent_epoch or 0

            if payout.route == "personal":
                payer_key = await bot.resolve_worker_key(session, interaction.user.id)
                if payer_key is None:
                    await interaction.followup.send(
                        "You have no registered key to verify a personal payment. Use `/register-key`.",
                        ephemeral=True,
                    )
                    return
                outcome = await bot.engine.verify_payment_personal(
                    payer_key, recipient_id=payout.worker_torn_id, amount=payout.amount, after_ts=after
                )
            else:  # default to vault route (officer key)
                outcome = await bot.engine.verify_payment_vault(
                    recipient_id=payout.worker_torn_id, amount=payout.amount, after_ts=after
                )

            payout.status = (
                PayoutStatus.CONFIRMED if outcome.status is VerifyStatus.PASS else PayoutStatus.REVIEW
            )
            payout.matched_log_id = outcome.matched_id
            await session.commit()
            await interaction.followup.send(
                embed=embeds.payout_embed(payout),
                content=f"Payment verification: **{outcome.status.value.upper()}** — {outcome.message}",
            )


# --- helpers --------------------------------------------------------------

def _is_admin(interaction: discord.Interaction, bot: "MSSBot") -> bool:
    member = interaction.user
    role_ids = {r.id for r in getattr(member, "roles", [])}
    return bot.settings.admin_role_id in role_ids


async def _worker_torn_id(bot: "MSSBot", session, discord_id: int) -> int | None:
    from sqlalchemy import select

    from ..models import RegisteredKey

    row = (
        await session.execute(select(RegisteredKey).where(RegisteredKey.discord_id == discord_id))
    ).scalar_one_or_none()
    return row.torn_id if row else None


async def _post_to_log_channel(bot: "MSSBot", interaction: discord.Interaction, embed: discord.Embed) -> None:
    channel = bot.get_channel(bot.settings.log_channel_id)
    if isinstance(channel, discord.abc.Messageable):
        await channel.send(embed=embed)
