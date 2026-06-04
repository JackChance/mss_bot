# MSS — Torn Service Verification Bot

A Discord bot for Torn City factions that **automatically verifies** in-game
service actions (bounty placements, revives, attacks/hospitalizations, payments)
and attributes them back to a tracked service request — removing the manual
"paste your logs as proof" and "mark payment complete" steps.

## How it works (and why it's ToS-safe)

- **The bot never performs in-game actions.** Torn's API is read-only, and
  automating actions violates Torn's rules. Humans still do every revive, bounty,
  attack, and payment.
- **The bot only reads the Torn API to confirm an action happened.** Because the
  bot makes the API calls itself with keys it holds, the data flows Torn → server
  with no client in the middle to forge — verification is tamper-proof.
- **Minimal trust ask.** Attacks and faction-vault payments are confirmed with a
  single faction-officer key. Bounty/revive verification uses a worker's
  **custom-scoped** key that exposes *only* the relevant log categories.

See [basic_flow.md](basic_flow.md) for the request lifecycle and
the architecture/plan in `.claude/plans/`.

## Setup

```bash
python -m venv .venv
.venv\Scripts\activate          # Windows
pip install -e ".[dev]"
copy .env.example .env          # then fill in values
python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"  # MSS_KEY_ENCRYPTION_SECRET
mss-bot
```

## Test

```bash
pytest
```
