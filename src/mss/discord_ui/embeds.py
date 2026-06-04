"""Embed builders for tracking channels and the audit log channel."""

from __future__ import annotations

import discord

from ..models import PayoutRequest, ServiceRequest
from ..verify.common import VerifyOutcome, VerifyStatus

_STATUS_COLOR = {
    VerifyStatus.PASS: discord.Color.green(),
    VerifyStatus.REVIEW: discord.Color.gold(),
    VerifyStatus.PENDING: discord.Color.light_grey(),
    VerifyStatus.FAIL: discord.Color.red(),
    VerifyStatus.ERROR: discord.Color.dark_red(),
}


def request_embed(req: ServiceRequest) -> discord.Embed:
    embed = discord.Embed(
        title=f"#{req.id} · {req.action.value.title()} request",
        color=discord.Color.blurple(),
    )
    embed.add_field(name="Target (Torn ID)", value=str(req.target_torn_id))
    if req.amount is not None:
        embed.add_field(name="Amount", value=f"${req.amount:,}")
    embed.add_field(name="Status", value=req.status.value, inline=False)
    embed.add_field(name="Client", value=f"<@{req.client_discord_id}>")
    if req.worker_discord_id:
        embed.add_field(name="Worker", value=f"<@{req.worker_discord_id}>")
    embed.set_footer(text="The bot verifies completion via the read-only Torn API.")
    return embed


def proof_embed(req: ServiceRequest, outcome: VerifyOutcome) -> discord.Embed:
    embed = discord.Embed(
        title=f"#{req.id} · Verification: {outcome.status.value.upper()}",
        description=outcome.message,
        color=_STATUS_COLOR.get(outcome.status, discord.Color.greyple()),
    )
    if outcome.matched_id:
        embed.add_field(name="Matched log/attack id", value=f"`{outcome.matched_id}`", inline=False)
    for key, value in outcome.proof.items():
        if key == "type":
            continue
        display = f"${value:,}" if key == "amount" and isinstance(value, int) else str(value)
        embed.add_field(name=key.replace("_", " ").title(), value=display)
    embed.set_footer(text="Source: Torn API (server-side read). Workers cannot forge this.")
    return embed


def payout_embed(payout: PayoutRequest) -> discord.Embed:
    embed = discord.Embed(
        title=f"Payout #{payout.id}",
        color=discord.Color.teal(),
    )
    embed.add_field(name="Worker", value=f"<@{payout.worker_discord_id}>")
    embed.add_field(name="Torn ID", value=str(payout.worker_torn_id))
    embed.add_field(name="Amount", value=f"${payout.amount:,}")
    embed.add_field(name="Status", value=payout.status.value, inline=False)
    if payout.route:
        embed.add_field(name="Route", value=payout.route)
    return embed
