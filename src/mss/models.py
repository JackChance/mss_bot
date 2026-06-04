"""SQLAlchemy ORM models for requests, registered keys, and verification results."""

from __future__ import annotations

import enum
from datetime import datetime, timezone

from sqlalchemy import BigInteger, DateTime, Enum, Integer, String, Text
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

from .torn.keys import ActionType


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


class Base(DeclarativeBase):
    pass


class RequestStatus(str, enum.Enum):
    OPEN = "open"          # created, awaiting approval
    APPROVED = "approved"  # payment collected + approved, awaiting claim
    CLAIMED = "claimed"    # a worker claimed it
    PENDING = "pending"    # verify attempted, action not yet found (retrying)
    VERIFIED = "verified"  # action confirmed via Torn API, balance issued
    REVIEW = "review"      # ambiguous/failed match -> needs admin
    CANCELLED = "cancelled"


class ServiceRequest(Base):
    __tablename__ = "service_requests"

    id: Mapped[int] = mapped_column(primary_key=True)
    action: Mapped[ActionType] = mapped_column(Enum(ActionType))
    status: Mapped[RequestStatus] = mapped_column(
        Enum(RequestStatus), default=RequestStatus.OPEN
    )

    # Torn target the action must be performed on, plus optional amount (bounty/payment).
    target_torn_id: Mapped[int] = mapped_column(Integer)
    amount: Mapped[int | None] = mapped_column(BigInteger, nullable=True)

    # Discord bookkeeping
    client_discord_id: Mapped[int] = mapped_column(BigInteger)
    worker_discord_id: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    worker_torn_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    channel_id: Mapped[int | None] = mapped_column(BigInteger, nullable=True)

    # Verification audit trail
    claimed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    matched_log_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)

    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, onupdate=_utcnow
    )

    @property
    def claimed_epoch(self) -> int | None:
        return int(self.claimed_at.timestamp()) if self.claimed_at else None


class RegisteredKey(Base):
    """A worker's custom-scoped Torn API key (encrypted at rest)."""

    __tablename__ = "registered_keys"

    id: Mapped[int] = mapped_column(primary_key=True)
    discord_id: Mapped[int] = mapped_column(BigInteger, unique=True, index=True)
    torn_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    encrypted_key: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)


class PayoutStatus(str, enum.Enum):
    REQUESTED = "requested"
    SENT = "sent"          # admin issued payment in Torn, awaiting confirmation
    CONFIRMED = "confirmed"  # confirmed via Torn API
    REVIEW = "review"


class PayoutRequest(Base):
    __tablename__ = "payout_requests"

    id: Mapped[int] = mapped_column(primary_key=True)
    worker_discord_id: Mapped[int] = mapped_column(BigInteger)
    worker_torn_id: Mapped[int] = mapped_column(Integer)
    amount: Mapped[int] = mapped_column(BigInteger)
    status: Mapped[PayoutStatus] = mapped_column(
        Enum(PayoutStatus), default=PayoutStatus.REQUESTED
    )
    # "vault" (officer key) or "personal" (paying admin's key); set when sent.
    route: Mapped[str | None] = mapped_column(String(16), nullable=True)
    payer_discord_id: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    matched_log_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    channel_id: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)

    @property
    def sent_epoch(self) -> int | None:
        return int(self.sent_at.timestamp()) if self.sent_at else None
