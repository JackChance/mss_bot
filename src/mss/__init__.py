"""MSS — Torn City faction service-verification Discord bot.

The bot never performs in-game actions (Torn's API is read-only and automating
actions is against Torn's rules). It only *reads* the Torn API to confirm that a
human-performed action (bounty, revive, attack, payment) actually happened, then
attributes it back to a tracked service request.
"""

__version__ = "0.1.0"
