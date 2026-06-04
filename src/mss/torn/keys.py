"""Helpers for the action-type taxonomy and for building scoped key-creation URLs.

Workers register a Torn API key that the bot uses to read their activity log. We
hand them a pre-filled key-creation URL so they grant *only* the log categories
needed for the actions they'll verify — nothing else about their account.
"""

from __future__ import annotations

import enum
from urllib.parse import urlencode

# Torn's "create key" page; pre-fillable via query params after the hash.
ADD_KEY_BASE = "https://www.torn.com/preferences.php#tab=api?step=addNewKey"


class ActionType(str, enum.Enum):
    BOUNTY = "bounty"
    REVIVE = "revive"
    ATTACK = "attack"
    PAYMENT = "payment"


# Whether an action is verified from faction-wide data (one officer key, no worker
# key needed) or from the worker's personal activity log (worker key required).
FACTION_SOURCED: frozenset[ActionType] = frozenset({ActionType.ATTACK})
# Payment can be either route; resolved per-request (see verify/payment.py).

# Human-readable log *category* names we expect to scope worker keys to. The exact
# integer ids are resolved at runtime (see logtypes.py) because Torn assigns them
# and they can change; we match on these name substrings (case-insensitive).
WORKER_LOG_CATEGORY_NAMES: dict[ActionType, tuple[str, ...]] = {
    ActionType.BOUNTY: ("bounty",),
    ActionType.REVIVE: ("revive", "reviving"),
    ActionType.PAYMENT: ("money", "send"),  # personal-wallet payment route
}


def worker_categories_for(actions: list[ActionType]) -> tuple[str, ...]:
    """Distinct category-name hints for the worker-sourced actions requested."""
    names: list[str] = []
    for action in actions:
        for name in WORKER_LOG_CATEGORY_NAMES.get(action, ()):  # skip faction-sourced
            if name not in names:
                names.append(name)
    return tuple(names)


def build_key_creation_url(
    *, title: str = "MSS Verification", log_category_ids: list[int] | None = None
) -> str:
    """Build a pre-filled custom-key creation URL scoped to ``user -> log``.

    If ``log_category_ids`` is provided, the key is further restricted to those
    categories (Torn allows up to 10). The user still clicks "Create" and pastes
    the resulting key back to the bot.
    """
    params: dict[str, str] = {"title": title, "user": "log"}
    if log_category_ids:
        # Torn accepts a comma-separated category whitelist alongside the log selection.
        params["logCategories"] = ",".join(str(i) for i in log_category_ids[:10])
    return f"{ADD_KEY_BASE}&{urlencode(params)}"
