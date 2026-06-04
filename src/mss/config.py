"""Runtime configuration, loaded from environment / .env (prefix ``MSS_``)."""

from __future__ import annotations

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="MSS_",
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # Discord
    discord_token: str
    guild_id: int
    log_channel_id: int
    admin_role_id: int

    # Torn — one faction-officer key, custom-scoped to faction attacks + money/news.
    # Used for tamper-proof verification of attacks and vault payments.
    officer_api_key: str

    # Security — Fernet key for encrypting registered worker keys at rest.
    key_encryption_secret: str

    # Storage
    database_url: str = "sqlite+aiosqlite:///mss.db"

    # Tuning
    verify_retries: int = 4
    verify_retry_delay_seconds: float = 12.0
    rate_limit_per_minute: int = 90


_settings: Settings | None = None


def get_settings() -> Settings:
    """Return the process-wide settings singleton."""
    global _settings
    if _settings is None:
        _settings = Settings()  # type: ignore[call-arg]
    return _settings
