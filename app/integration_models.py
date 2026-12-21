"""Metrapi and personal Telegram integration persistence."""
from __future__ import annotations

from datetime import datetime, timezone
from uuid import uuid4

from sqlalchemy import (
    Boolean, DateTime, ForeignKey, Index, Integer, String, Text,
    UniqueConstraint, Uuid, BigInteger, JSON,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base

_JSON_TYPE = JSON().with_variant(JSONB, "postgresql")


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class IntegrationSettings(Base):
    __tablename__ = "integration_settings"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, default=1)
    metrapi_key_enc: Mapped[str | None] = mapped_column(Text)
    telegram_bot_token_enc: Mapped[str | None] = mapped_column(Text)
    telegram_proxy_enc: Mapped[str | None] = mapped_column(Text)
    telegram_bot_username: Mapped[str | None] = mapped_column(String(80))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow)


class MetrapiSearchCursor(Base):
    """One bounded initial snapshot per saved search; change feed is shared globally."""
    __tablename__ = "metrapi_search_cursors"

    saved_search_id: Mapped[object] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("saved_searches.id", ondelete="CASCADE"), primary_key=True
    )
    filter_snapshot: Mapped[dict] = mapped_column(_JSON_TYPE, nullable=False, default=dict)
    items_cursor: Mapped[str | None] = mapped_column(Text)
    items_started: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    seeded: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    last_sync_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_error: Mapped[str | None] = mapped_column(Text)


class MetrapiCatalogSeed(Base):
    """Persistent initial-history import requested by a city/region catalogue filter."""

    __tablename__ = "metrapi_catalog_seeds"
    __table_args__ = (
        Index("metrapi_catalog_seeds_pending_idx", "seeded", "last_sync_at"),
    )

    scope_hash: Mapped[str] = mapped_column(String(64), primary_key=True)
    filters: Mapped[dict] = mapped_column(_JSON_TYPE, nullable=False, default=dict)
    items_cursor: Mapped[str | None] = mapped_column(Text)
    seeded: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    last_sync_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_error: Mapped[str | None] = mapped_column(Text)


class MetrapiFeedScope(Base):
    """Independent change-feed cursor for each distinct geography watched by users."""
    __tablename__ = "metrapi_feed_scopes"
    __table_args__ = (
        Index("metrapi_feed_scopes_poll_idx", "last_polled_at"),
    )

    scope_hash: Mapped[str] = mapped_column(String(64), primary_key=True)
    filters: Mapped[dict] = mapped_column(_JSON_TYPE, nullable=False, default=dict)
    cursor: Mapped[str | None] = mapped_column(Text)
    last_polled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_error: Mapped[str | None] = mapped_column(Text)


class RealtyWorkerState(Base):
    """Singleton cursors and Telegram update offset for the one worker process."""
    __tablename__ = "realty_worker_state"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, default=1)
    feed_cursor: Mapped[str | None] = mapped_column(Text)
    feed_scope_hash: Mapped[str | None] = mapped_column(String(64))
    delisted_cursor: Mapped[str | None] = mapped_column(Text)
    telegram_update_offset: Mapped[int | None] = mapped_column(BigInteger)
    next_channel: Mapped[str] = mapped_column(String(20), nullable=False, default="feed")
    last_metrapi_request_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_worker_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_error: Mapped[str | None] = mapped_column(Text)


class TelegramLink(Base):
    __tablename__ = "telegram_links"
    __table_args__ = (
        UniqueConstraint("chat_id", name="uq_telegram_links_chat_id"),
        Index("telegram_links_enabled_idx", "enabled"),
    )

    user_id: Mapped[object] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("web_users.id", ondelete="CASCADE"), primary_key=True
    )
    chat_id: Mapped[str] = mapped_column(String(80), nullable=False)
    username: Mapped[str | None] = mapped_column(String(80))
    first_name: Mapped[str | None] = mapped_column(String(120))
    linked_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)
    enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)


class TelegramLinkToken(Base):
    __tablename__ = "telegram_link_tokens"
    __table_args__ = (
        Index("telegram_link_tokens_user_expiry_idx", "user_id", "expires_at"),
    )

    token_hash: Mapped[str] = mapped_column(String(64), primary_key=True)
    user_id: Mapped[object] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("web_users.id", ondelete="CASCADE"), nullable=False
    )
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class TelegramDelivery(Base):
    __tablename__ = "telegram_deliveries"
    __table_args__ = (
        UniqueConstraint("user_id", "event_seq", name="uq_telegram_delivery_event"),
        Index("telegram_deliveries_sent_idx", "sent_at"),
        Index("telegram_deliveries_due_idx", "status", "next_attempt_at"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[object] = mapped_column(Uuid(as_uuid=True), ForeignKey("web_users.id", ondelete="CASCADE"), nullable=False)
    saved_search_id: Mapped[object] = mapped_column(Uuid(as_uuid=True), ForeignKey("saved_searches.id", ondelete="CASCADE"), nullable=False)
    event_seq: Mapped[str] = mapped_column(String(100), nullable=False)
    event_type: Mapped[str] = mapped_column(String(20), nullable=False)
    message_text: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="pending")
    attempts: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    next_attempt_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)
    last_error: Mapped[str | None] = mapped_column(Text)
    sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
