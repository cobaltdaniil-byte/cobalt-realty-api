"""Single-process Metrapi synchronizer and Telegram notification worker.

Run as a separate systemd service: python -m app.worker
"""
from __future__ import annotations

import hashlib
import html
import json
import logging
import os
import time
from datetime import datetime, timedelta, timezone

from sqlalchemy import func, or_
from sqlalchemy.orm import Session

from app.database import SessionLocal, init_db
from app.catalog_config import canonical_catalog_city
from app.integration_models import (
    IntegrationSettings, MetrapiCatalogSeed, MetrapiFeedScope, MetrapiSearchCursor, RealtyWorkerState,
    TelegramDelivery, TelegramLink, TelegramLinkToken,
)
from app.metrapi_client import (
    MetrapiClient, MetrapiError, item_matches_filters, item_to_listing_payload,
    search_filters, reserve_request_slot, parse_iso_datetime,
)
from app.models import ListingPriceHistory, PropertyObject, SavedSearch, SellerEntity, SourceListing, WebUser
from app.persistence import create_or_update_listing
from app.schemas import ListingCreateRequest
from app.secret_store import decrypt_secret
from app.telegram_client import TelegramBot, TelegramError

logging.basicConfig(
    level=os.getenv("LOG_LEVEL", "INFO"),
    format="%(asctime)s %(levelname)s %(name)s %(message)s",
)
logger = logging.getLogger("cobalt-realty-worker")
# One shared read request every 30 seconds across history imports and live feeds.
# This is intentionally much slower than Metrapi's hard minimum of two seconds.
REQUEST_INTERVAL_SECONDS = 30.0
# Local worker tick keeps Telegram outbox and link updates responsive; it does not
# make a Metrapi request unless the 30-second global slot and feed schedule allow it.
WORKER_TICK_INTERVAL_SECONDS = 5.0
# A city's incremental feed is checked every ten minutes after its initial snapshot.
METRAPI_FEED_POLL_INTERVAL_SECONDS = 600.0
# Global pause after provider errors; 429 retry_after is also honored by the main loop.
METRAPI_RETRY_GATE_SECONDS = 180.0
METRAPI_DELISTED_POLL_INTERVAL_SECONDS = 1800.0
# Full-access Metrapi permits up to 1000 rows per page; larger pages reduce quota use.
SEED_PAGE_LIMIT = 1000
FEED_PAGE_LIMIT = 1000
DELISTED_PAGE_LIMIT = 1000
TELEGRAM_POLL_INTERVAL_SECONDS = 10.0
_LAST_TELEGRAM_POLL_MONOTONIC = 0.0


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _get_or_create_state(db: Session) -> RealtyWorkerState:
    state = db.get(RealtyWorkerState, 1)
    if state is None:
        state = RealtyWorkerState(id=1, next_channel="feed")
        db.add(state)
        db.commit()
        db.refresh(state)
    return state


def _get_credentials(db: Session) -> tuple[str | None, str | None, str | None]:
    config = db.get(IntegrationSettings, 1)
    if not config:
        return None, None, None
    return (
        decrypt_secret(config.metrapi_key_enc),
        decrypt_secret(config.telegram_bot_token_enc),
        decrypt_secret(config.telegram_proxy_enc),
    )


def _api_get(db: Session, client: MetrapiClient, path: str, params: dict) -> dict:
    reserve_request_slot(db, REQUEST_INTERVAL_SECONDS)
    return client.get(path, params)


def _active_searches(db: Session) -> list[SavedSearch]:
    return (
        db.query(SavedSearch)
        .join(WebUser, SavedSearch.user_id == WebUser.id)
        .filter(WebUser.is_active.is_(True))
        .order_by(SavedSearch.created_at.asc())
        .all()
    )


def _has_location(filters: dict) -> bool:
    return bool(filters.get("city") or filters.get("locality") or filters.get("region"))


def _catalog_city_filter(filters: dict) -> str | None:
    value = filters.get("locality") or filters.get("city")
    return canonical_catalog_city(str(value)) if value else None


def _is_supported_city_filter(filters: dict) -> bool:
    return _catalog_city_filter(filters) is not None


def _ensure_search_cursors(db: Session, searches: list[SavedSearch]) -> None:
    active_ids = {row.id for row in searches}
    for search in searches:
        cursor = db.get(MetrapiSearchCursor, search.id)
        filters = dict(search.filters or {})
        if cursor is None:
            cursor = MetrapiSearchCursor(
                saved_search_id=search.id,
                filter_snapshot=filters,
                items_started=False,
                seeded=False,
            )
            db.add(cursor)
        elif cursor.filter_snapshot != filters:
            cursor.filter_snapshot = filters
            cursor.items_cursor = None
            cursor.items_started = False
            cursor.seeded = False
            cursor.last_error = None
    # Saved-search deletion cascades in PostgreSQL; clean orphan rows in SQLite tests too.
    for cursor in db.query(MetrapiSearchCursor).all():
        if cursor.saved_search_id not in active_ids:
            db.delete(cursor)
    db.commit()


def _persist_item(db: Session, item: dict) -> bool:
    payload = item_to_listing_payload(item)
    if payload is None:
        return False
    # Only the three explicitly selected cities are imported into this private catalogue.
    if not _is_supported_city_filter({"city": payload.get("city")}):
        return False
    try:
        request = ListingCreateRequest.model_validate(payload)
        listing = create_or_update_listing(db, request)
        # Metrapi includes a compact price history on list/feed records. Import it once,
        # without duplicating observations already stored by previous sync runs.
        for point in (item.get("price_history") or []):
            if not isinstance(point, dict) or point.get("new") is None:
                continue
            observed_at = point.get("at")
            try:
                parsed_at = parse_iso_datetime(observed_at)
                price_value = float(point["new"])
                if parsed_at is None:
                    continue
            except (TypeError, ValueError):
                continue
            exists = db.query(ListingPriceHistory.id).filter(
                ListingPriceHistory.source_listing_id == listing.id,
                ListingPriceHistory.observed_at == parsed_at,
                ListingPriceHistory.price == price_value,
            ).first()
            if not exists:
                db.add(ListingPriceHistory(
                    source_listing_id=listing.id,
                    price=price_value,
                    currency="RUB",
                    observed_at=parsed_at,
                    change_kind="metrapi_history",
                ))
        db.commit()
        return True
    except Exception:
        db.rollback()
        logger.exception("Metrapi listing could not be normalized (source=%s id=%s)", item.get("source"), item.get("source_id"))
        return False


def _format_notification(item: dict, event: str) -> str:
    title = html.escape(str(item.get("title") or "Новое объявление"))
    address = html.escape(str(item.get("address") or item.get("locality") or item.get("region") or "Адрес не указан"))
    price = item.get("price")
    try:
        price_text = f"{float(price):,.0f}".replace(",", " ") + " ₽"
    except (TypeError, ValueError):
        price_text = "Цена не указана"
    area = item.get("area_total")
    rooms = item.get("rooms")
    facts = []
    if rooms is not None:
        facts.append(f"{html.escape(str(rooms))} комн.")
    if area is not None:
        facts.append(f"{html.escape(str(area))} м²")
    price_unit = str(item.get("price_unit") or "").strip()
    price_period = str(item.get("price_period") or "").strip()
    if price_unit:
        price_text += " " + html.escape(price_unit)
    if price_period:
        price_text += " " + html.escape(price_period)
    source = html.escape(str(item.get("source") or "источник"))
    source_url = item.get("url") if isinstance(item.get("url"), str) and item.get("url", "").startswith("https://") else None
    headline = "Новое в ленте Metrapi" if event == "new" else "Изменилась цена"
    published = parse_iso_datetime(item.get("published_at") or item.get("first_seen"))
    published_text = f"Опубликовано на площадке: {published.astimezone(timezone.utc).strftime('%d.%m.%Y')}\n" if published else ""
    event_at = parse_iso_datetime(item.get("event_at"))
    event_text = f"Появилось в ленте Metrapi: {event_at.astimezone(timezone.utc).strftime('%d.%m.%Y %H:%M UTC')}\n" if event_at else ""
    previous = item.get("price_prev")
    previous_text = ""
    if event == "price" and previous:
        try:
            previous_text = f"\nПредыдущая цена: {float(previous):,.0f} ₽".replace(",", " ")
        except (TypeError, ValueError):
            pass
    link = f'\n<a href="{html.escape(source_url, quote=True)}">Открыть объявление</a>' if source_url else ""
    return (
        f"<b>{headline}</b>\n<b>{title}</b>\n{address}\n"
        + (" · ".join(facts) + "\n" if facts else "")
        + published_text
        + event_text
        + f"<b>{html.escape(price_text)}</b>{previous_text}\nИсточник: {source}{link}"
    )[:3900]


def _notify_matching_users(db: Session, item: dict, event: str, bot: TelegramBot | None) -> None:
    """Create durable per-user deliveries; the outbox dispatcher sends them separately."""
    if bot is None:
        return
    event_seq = item.get("event_seq")
    if event_seq is None:
        return
    searches = _active_searches(db)
    for search in searches:
        filters = search.filters or {}
        if not _has_location(filters) or not item_matches_filters(item, filters):
            continue
        if filters.get("private_owner_only"):
            listing = db.query(SourceListing).filter(
                SourceListing.source == str(item.get("source") or ""),
                SourceListing.source_listing_id == str(item.get("source_id") or ""),
            ).one_or_none()
            seller = db.get(SellerEntity, listing.seller_entity_id) if listing and listing.seller_entity_id else None
            if seller is None or seller.seller_type != "private_owner" or seller.needs_review:
                continue
        link = db.get(TelegramLink, search.user_id)
        if not link or not link.enabled:
            continue
        delivery = db.query(TelegramDelivery).filter(
            TelegramDelivery.user_id == search.user_id,
            TelegramDelivery.event_seq == str(event_seq),
        ).first()
        if delivery:
            continue
        db.add(TelegramDelivery(
            user_id=search.user_id,
            saved_search_id=search.id,
            event_seq=str(event_seq),
            event_type=event,
            message_text=_format_notification(item, event),
            status="pending",
            attempts=0,
            next_attempt_at=_utcnow(),
        ))
        db.commit()


def _dispatch_pending_telegram(db: Session, bot: TelegramBot | None, limit: int = 20) -> None:
    """Send queued messages with bounded exponential retry, without blocking feed ingestion."""
    if bot is None:
        return
    now = _utcnow()
    pending = (
        db.query(TelegramDelivery)
        .filter(
            TelegramDelivery.status == "pending",
            TelegramDelivery.next_attempt_at <= now,
        )
        .order_by(TelegramDelivery.id.asc())
        .limit(limit)
        .all()
    )
    for delivery in pending:
        user = db.get(WebUser, delivery.user_id)
        link = db.get(TelegramLink, delivery.user_id)
        if user is None or not user.is_active:
            delivery.status = "cancelled"
            db.add(delivery)
            db.commit()
            continue
        if link is None or not link.enabled:
            # Keep pending; the user may reconnect Telegram later.
            continue
        try:
            bot.send_message(link.chat_id, delivery.message_text)
            delivery.status = "sent"
            delivery.sent_at = _utcnow()
            delivery.last_error = None
            db.add(delivery)
            db.commit()
        except TelegramError as exc:
            delivery.attempts += 1
            delivery.last_error = str(exc)[:400]
            delay = min(3600, 5 * (2 ** min(delivery.attempts, 9)))
            delivery.next_attempt_at = _utcnow() + timedelta(seconds=delay)
            if delivery.attempts >= 20:
                delivery.status = "failed"
            db.add(delivery)
            db.commit()
            logger.warning(
                "Telegram outbox retry scheduled (delivery=%s attempts=%s delay=%s)",
                delivery.id, delivery.attempts, delay
            )


def _process_telegram_updates(db: Session, bot: TelegramBot | None) -> None:
    global _LAST_TELEGRAM_POLL_MONOTONIC
    if bot is None:
        return
    now_monotonic = time.monotonic()
    if now_monotonic - _LAST_TELEGRAM_POLL_MONOTONIC < TELEGRAM_POLL_INTERVAL_SECONDS:
        return
    _LAST_TELEGRAM_POLL_MONOTONIC = now_monotonic
    state = _get_or_create_state(db)
    try:
        updates = bot.get_updates(state.telegram_update_offset)
    except TelegramError as exc:
        # A configured webhook prevents getUpdates. Keep the error visible but do not kill ingestion.
        state.last_error = f"Telegram: {str(exc)[:400]}"
        db.commit()
        return
    for update in updates:
        update_id = update.get("update_id")
        message = update.get("message") or {}
        chat = message.get("chat") or {}
        text = str(message.get("text") or "").strip()
        chat_id = str(chat.get("id") or "")
        sender = message.get("from") or {}
        if text.startswith("/start ") and chat_id and chat.get("type") == "private":
            raw_token = text.split(maxsplit=1)[1][:200]
            token_hash = hashlib.sha256(raw_token.encode("utf-8")).hexdigest()
            token = db.get(TelegramLinkToken, token_hash)
            target_user = db.get(WebUser, token.user_id) if token else None
            token_expires_at = token.expires_at if token else None
            if token_expires_at is not None and token_expires_at.tzinfo is None:
                token_expires_at = token_expires_at.replace(tzinfo=timezone.utc)
            if token and target_user and target_user.is_active and token.used_at is None and token_expires_at > _utcnow():
                existing_chat = db.query(TelegramLink).filter(TelegramLink.chat_id == chat_id).one_or_none()
                if existing_chat is None or existing_chat.user_id == token.user_id:
                    link = db.get(TelegramLink, token.user_id)
                    if link is None:
                        link = TelegramLink(user_id=token.user_id, chat_id=chat_id)
                    link.chat_id = chat_id
                    link.username = sender.get("username")
                    link.first_name = sender.get("first_name")
                    link.enabled = True
                    token.used_at = _utcnow()
                    db.add(link)
                    db.add(token)
                    db.commit()
                    try:
                        bot.send_message(chat_id, "✅ Telegram подключён к вашему аккаунту Cobalt Realty. Уведомления будут приходить по сохранённым поискам.")
                    except TelegramError:
                        logger.exception("Could not send Telegram link confirmation")
                else:
                    try:
                        bot.send_message(chat_id, "Этот Telegram-аккаунт уже связан с другим пользователем Cobalt Realty.")
                    except TelegramError:
                        pass
            else:
                try:
                    bot.send_message(chat_id, "Ссылка подключения недействительна или уже истекла. Создайте новую в личном кабинете Cobalt Realty.")
                except TelegramError:
                    pass
        if update_id is not None:
            state.telegram_update_offset = int(update_id) + 1
            db.add(state)
            db.commit()


def _search_feed_scope(filters: dict) -> dict | None:
    """Return one allowed city geography; personal criteria are matched locally."""
    city = _catalog_city_filter(filters)
    if not city:
        return None
    return {
        "locality": city,
        "realty_type": ["flat", "house", "land", "commercial"],
    }


def _ensure_feed_scopes(db: Session, searches: list[SavedSearch]) -> None:
    desired: dict[str, dict] = {}
    for search in searches:
        geographic = _search_feed_scope(search.filters or {})
        if not geographic:
            continue
        scope_hash = hashlib.sha256(
            json.dumps(geographic, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
        ).hexdigest()
        desired[scope_hash] = geographic

    # Historical city snapshots also need a live change-feed cursor. Remove any
    # old broad-region or out-of-scope requests so they cannot consume API quota.
    for seed in db.query(MetrapiCatalogSeed).all():
        city = _catalog_city_filter(seed.filters or {})
        if not city:
            db.delete(seed)
            continue
        filters = {"locality": city, "realty_type": ["flat", "house", "land", "commercial"]}
        if seed.filters != filters:
            seed.filters = filters
            db.add(seed)
        desired[seed.scope_hash] = filters

    existing = {row.scope_hash: row for row in db.query(MetrapiFeedScope).all()}
    for scope_hash, geographic in desired.items():
        row = existing.get(scope_hash)
        if row is None:
            db.add(MetrapiFeedScope(scope_hash=scope_hash, filters=geographic))
        elif row.filters != geographic:
            row.filters = geographic
            row.cursor = None
            row.last_polled_at = None
            row.last_error = None
            db.add(row)
    for scope_hash, row in existing.items():
        if scope_hash not in desired:
            db.delete(row)
    db.commit()


def _seed_one_catalog_scope(db: Session, client: MetrapiClient) -> bool:
    """Import one historical page for one of the three allowed catalogue cities."""
    retry_cutoff = _utcnow() - timedelta(seconds=METRAPI_RETRY_GATE_SECONDS)
    candidates = (
        db.query(MetrapiCatalogSeed)
        .filter(
            MetrapiCatalogSeed.seeded.is_(False),
            or_(
                MetrapiCatalogSeed.last_error.is_(None),
                MetrapiCatalogSeed.last_sync_at.is_(None),
                MetrapiCatalogSeed.last_sync_at <= retry_cutoff,
            ),
        )
        .all()
    )
    candidates = [
        candidate for candidate in candidates
        if _catalog_city_filter(candidate.filters or {}) is not None
    ]

    # Give a city with no imported objects its first successful historical
    # page before continuing already-populated catalogues. This is especially
    # important after a provider 429: otherwise older, larger city snapshots
    # could keep taking turns before a newly selected city gets its first page.
    city_object_counts: dict[str, int] = {}
    for city_name, count in (
        db.query(PropertyObject.city, func.count(PropertyObject.id))
        .filter(PropertyObject.merged_into_id.is_(None), PropertyObject.city.isnot(None))
        .group_by(PropertyObject.city)
        .all()
    ):
        city = _catalog_city_filter({"city": city_name})
        if city:
            city_object_counts[city] = city_object_counts.get(city, 0) + int(count or 0)

    def scope_priority(candidate: MetrapiCatalogSeed) -> tuple[int, str, str, str]:
        filters = candidate.filters or {}
        city = _catalog_city_filter(filters) or ""
        # Empty cities first; then oldest last-sync timestamp for fair paging.
        empty_city_priority = 0 if city_object_counts.get(city, 0) == 0 else 1
        synced = candidate.last_sync_at
        if synced is None:
            synced_key = ""
        elif synced.tzinfo is None:
            synced_key = synced.replace(tzinfo=timezone.utc).isoformat()
        else:
            synced_key = synced.astimezone(timezone.utc).isoformat()
        return empty_city_priority, synced_key, city, candidate.scope_hash

    scope = min(candidates, key=scope_priority) if candidates else None
    if scope is None:
        return False

    filters = dict(scope.filters or {})
    selected_city = _catalog_city_filter(filters)
    logger.info(
        "Metrapi catalogue backfill selected city=%s objects=%s cursor=%s priority=%s",
        selected_city,
        city_object_counts.get(selected_city or "", 0),
        bool(scope.items_cursor),
        scope_priority(scope),
    )
    params = {**filters, "limit": SEED_PAGE_LIMIT, "price_history": 1}
    if scope.items_cursor:
        params["cursor"] = scope.items_cursor

    # Store an attempt time before contacting Metrapi. The global error gate
    # handles quota/transport failures and prevents a fast retry loop.
    scope.last_sync_at = _utcnow()
    db.add(scope)
    db.commit()

    try:
        response = _api_get(db, client, "/v1/items", params)
    except MetrapiError as exc:
        scope.last_error = str(exc)[:500]
        scope.last_sync_at = _utcnow()
        if exc.status_code == 400:
            # An invalid geographic filter cannot succeed on retry.
            scope.seeded = True
            db.add(scope)
            db.commit()
            logger.warning(
                "Metrapi catalogue backfill disabled after invalid scope=%s error=%s",
                scope.scope_hash[:12], exc,
            )
            return True
        # Keep the error visible in the selected city while respecting the
        # provider cooldown; the scope becomes eligible again after 3 minutes.
        db.add(scope)
        db.commit()
        logger.warning(
            "Metrapi catalogue backfill paused scope=%s status=%s retry_after=%s error=%s",
            scope.scope_hash[:12], exc.status_code, exc.retry_after, exc,
        )
        raise

    records = response.get("items") or []
    imported = 0
    for item in records:
        if isinstance(item, dict) and _persist_item(db, item):
            imported += 1
    next_cursor = response.get("next_cursor")
    scope.items_cursor = str(next_cursor) if next_cursor is not None else None
    scope.seeded = next_cursor is None
    scope.last_sync_at = _utcnow()
    scope.last_error = None
    db.add(scope)
    db.commit()
    logger.info(
        "Metrapi catalogue backfill scope=%s page=%s imported=%s complete=%s",
        scope.scope_hash[:12], len(records), imported, scope.seeded,
    )
    return True


def _poll_one_feed_scope(
    db: Session,
    client: MetrapiClient,
    bot: TelegramBot | None,
) -> bool:
    # Establish each new city cursor before starting its historical snapshot.
    # This prevents events arriving during pagination from falling before the live cursor.
    scope = (
        db.query(MetrapiFeedScope)
        .filter(
            MetrapiFeedScope.last_error.is_(None),
            MetrapiFeedScope.cursor.is_(None),
        )
        .order_by(MetrapiFeedScope.last_polled_at.asc().nullsfirst(), MetrapiFeedScope.scope_hash.asc())
        .first()
    )
    if scope is None:
        due_before = _utcnow() - timedelta(seconds=METRAPI_FEED_POLL_INTERVAL_SECONDS)
        scope = (
            db.query(MetrapiFeedScope)
            .filter(
                MetrapiFeedScope.last_error.is_(None),
                MetrapiFeedScope.last_polled_at <= due_before,
            )
            .order_by(MetrapiFeedScope.last_polled_at.asc().nullsfirst(), MetrapiFeedScope.scope_hash.asc())
            .first()
        )
    if scope is None:
        return False

    # Persist the attempt time before contacting the provider. A 429 or network
    # failure must not make the worker retry the same cursor every few seconds.
    scope.last_polled_at = _utcnow()
    db.add(scope)
    db.commit()
    filters = dict(scope.filters or {})
    if not scope.cursor:
        # Metrapi's first feed call establishes the live point and intentionally returns
        # an empty page. The one-time city snapshot imports historical listings separately.
        try:
            response = _api_get(db, client, "/v1/feed", {**filters, "limit": FEED_PAGE_LIMIT})
        except MetrapiError as exc:
            if exc.status_code != 400:
                raise
            scope.last_error = str(exc)[:500]
            db.add(scope)
            db.commit()
            logger.warning("Metrapi feed scope disabled after invalid filters scope=%s error=%s",
                           scope.scope_hash[:12], exc)
            return True
        scope.cursor = str(response.get("next_cursor") or "0")
        scope.last_polled_at = _utcnow()
        scope.last_error = None
        db.add(scope)
        db.commit()
        logger.info("Metrapi feed cursor initialized scope=%s", scope.scope_hash[:12])
        return True

    try:
        response = _api_get(db, client, "/v1/feed", {
            **filters, "cursor": scope.cursor, "limit": FEED_PAGE_LIMIT
        })
    except MetrapiError as exc:
        if exc.status_code != 400:
            raise
        scope.last_error = str(exc)[:500]
        db.add(scope)
        db.commit()
        logger.warning("Metrapi feed scope disabled after invalid filters scope=%s error=%s",
                       scope.scope_hash[:12], exc)
        return True
    records = response.get("items") or []
    for item in records:
        if not isinstance(item, dict):
            continue
        persisted = _persist_item(db, item)
        event = str(item.get("event") or "")
        if persisted and event in {"new", "price"}:
            _notify_matching_users(db, item, event, bot)

    next_cursor = response.get("next_cursor")
    if next_cursor is not None:
        scope.cursor = str(next_cursor)
    scope.last_polled_at = _utcnow()
    scope.last_error = None
    db.add(scope)
    db.commit()
    logger.info(
        "Metrapi scoped feed events=%s scope=%s cursor=%s",
        len(records), scope.scope_hash[:12], scope.cursor
    )
    return True


def _seed_one_search(db: Session, client: MetrapiClient, searches: list[SavedSearch]) -> bool:
    for search in searches:
        cursor = db.get(MetrapiSearchCursor, search.id)
        if cursor is None or cursor.seeded or not _has_location(cursor.filter_snapshot):
            continue
        # Finish the one-time snapshot at the shared 30-second global request pace.
        # Recurring updates use the separate ten-minute city feed timer.
        params = search_filters(cursor.filter_snapshot)
        params["limit"] = SEED_PAGE_LIMIT
        params["price_history"] = 1
        if cursor.items_cursor:
            params["cursor"] = cursor.items_cursor
        try:
            response = _api_get(db, client, "/v1/items", params)
        except MetrapiError as exc:
            if exc.status_code != 400:
                raise
            cursor.last_error = str(exc)[:500]
            cursor.seeded = True  # Skip this invalid snapshot until its filters are changed.
            cursor.last_sync_at = _utcnow()
            db.add(cursor)
            db.commit()
            logger.warning("Metrapi initial search disabled after invalid filters search=%s error=%s",
                           search.id, exc)
            return True
        records = response.get("items") or []
        imported = 0
        for item in records:
            if isinstance(item, dict) and _persist_item(db, item):
                imported += 1
        next_cursor = response.get("next_cursor")
        cursor.items_started = True
        cursor.items_cursor = str(next_cursor) if next_cursor is not None else None
        cursor.seeded = next_cursor is None
        cursor.last_sync_at = _utcnow()
        cursor.last_error = None
        db.add(cursor)
        db.commit()
        logger.info("Metrapi seed search=%s page=%s imported=%s seeded=%s", search.id, len(records), imported, cursor.seeded)
        return True
    return False




def _apply_delisted_events(db: Session, events: list[dict]) -> int:
    updated = 0
    for event in events:
        if not isinstance(event, dict):
            continue
        source = str(event.get("source") or "")
        source_id = str(event.get("source_id") or "")
        if not source or not source_id:
            continue
        listing = db.query(SourceListing).filter(
            SourceListing.source == source,
            SourceListing.source_listing_id == source_id,
        ).one_or_none()
        if listing is None:
            continue
        event_kind = event.get("event")
        if event_kind == "delisted":
            listing.status = "withdrawn"
            listing.removed_at = parse_iso_datetime(event.get("at")) or _utcnow()
        elif event_kind == "relisted":
            listing.status = "active"
            listing.removed_at = None
        else:
            continue
        db.add(listing)
        updated += 1
    return updated


def _process_delisted(db: Session, client: MetrapiClient) -> bool:
    """Track the global delisted feed no more than once every thirty minutes."""
    state = _get_or_create_state(db)
    last_poll = state.last_worker_at
    if last_poll is not None:
        if last_poll.tzinfo is None:
            last_poll = last_poll.replace(tzinfo=timezone.utc)
        if _utcnow() - last_poll < timedelta(seconds=METRAPI_DELISTED_POLL_INTERVAL_SECONDS):
            return False

    # Save the attempt timestamp before the request so rate-limit errors back off.
    state.last_worker_at = _utcnow()
    db.add(state)
    db.commit()
    if not state.delisted_cursor:
        # Process any events returned by the first page before persisting its cursor.
        response = _api_get(db, client, "/v1/feed/delisted", {"limit": DELISTED_PAGE_LIMIT})
        state = _get_or_create_state(db)
        updated = _apply_delisted_events(db, response.get("items") or [])
        cursor = response.get("next_cursor")
        state.delisted_cursor = str(cursor) if cursor is not None else "0"
        state.last_worker_at = _utcnow()
        db.add(state)
        db.commit()
        logger.info("Metrapi delisted initial events=%s updated=%s cursor=%s",
                    len(response.get("items") or []), updated, state.delisted_cursor)
        return True

    response = _api_get(db, client, "/v1/feed/delisted", {
        "cursor": state.delisted_cursor, "limit": DELISTED_PAGE_LIMIT
    })
    updated = _apply_delisted_events(db, response.get("items") or [])
    cursor = response.get("next_cursor")
    if cursor is not None:
        state.delisted_cursor = str(cursor)
    state.last_worker_at = _utcnow()
    db.add(state)
    db.commit()
    logger.info("Metrapi delisted events=%s updated=%s cursor=%s",
                len(response.get("items") or []), updated, state.delisted_cursor)
    return True


def tick() -> None:
    with SessionLocal() as db:
        try:
            api_key, telegram_token, proxy = _get_credentials(db)
        except Exception as exc:
            logger.exception("Could not decrypt integration credentials: %s", exc)
            return
        searches = _active_searches(db)
        scoped_searches = [
            search for search in searches
            if _has_location(search.filters or {}) and _is_supported_city_filter(search.filters or {})
        ]
        bot = TelegramBot(telegram_token, proxy) if telegram_token else None
        _process_telegram_updates(db, bot)
        _dispatch_pending_telegram(db, bot)
        # Telegram linking is independent from Metrapi. A bot can be connected
        # before the administrator enters the data-source API key.
        if not api_key:
            return

        # Keep only three city feeds. The one-time city snapshots are imported
        # separately; saved-search cursors do not trigger duplicate history scans.
        _ensure_feed_scopes(db, scoped_searches)
        catalog_seed_count = db.query(MetrapiCatalogSeed).count()
        pending_catalog_count = db.query(MetrapiCatalogSeed).filter(
            MetrapiCatalogSeed.seeded.is_(False)
        ).count()
        if not scoped_searches and not catalog_seed_count:
            return

        client = MetrapiClient(api_key)
        state = _get_or_create_state(db)
        # A provider error pauses every query, not just the cursor that received
        # the 429, so the shared key cannot be hit by a burst of retries.
        if state.last_error and state.last_worker_at is not None:
            last_error_at = state.last_worker_at
            if last_error_at.tzinfo is None:
                last_error_at = last_error_at.replace(tzinfo=timezone.utc)
            if _utcnow() - last_error_at < timedelta(seconds=METRAPI_RETRY_GATE_SECONDS):
                return
            state.last_error = None
            db.add(state)
            db.commit()

        # Establish live cursors first, before history pagination can take time.
        uninitialized_feeds = db.query(MetrapiFeedScope).filter(
            MetrapiFeedScope.cursor.is_(None),
            MetrapiFeedScope.last_error.is_(None),
        ).count()
        if uninitialized_feeds:
            _poll_one_feed_scope(db, client, bot)
            state = _get_or_create_state(db)
            state.next_channel = "catalog_seed"
            db.add(state)
            db.commit()
            return

        # Finish one-time history pages first, at most one API read every 30 seconds.
        if pending_catalog_count:
            did_catalog_seed = _seed_one_catalog_scope(db, client)
            if did_catalog_seed:
                state = _get_or_create_state(db)
                state.next_channel = "catalog_seed"
                db.add(state)
                db.commit()
                return

        # After the snapshot, monitor only the three city change feeds.
        # A separate global delisted feed is checked at most every 30 minutes.
        if state.next_channel == "delisted":
            _process_delisted(db, client)
            state = _get_or_create_state(db)
            state.next_channel = "feed"
        else:
            _poll_one_feed_scope(db, client, bot)
            state = _get_or_create_state(db)
            state.next_channel = "delisted"

        db.add(state)
        db.commit()


def main() -> None:
    init_db()
    logger.info("Cobalt Realty Metrapi/Telegram worker started")
    while True:
        started = time.monotonic()
        try:
            tick()
        except MetrapiError as exc:
            logger.warning("Metrapi request paused: %s", exc)
            with SessionLocal() as db:
                state = _get_or_create_state(db)
                state.last_error = str(exc)[:500]
                state.last_worker_at = _utcnow()
                if exc.status_code == 410:
                    # Metrapi cursors expire. Restart feed/delisted cursors and
                    # re-seed all saved searches idempotently; initial seed never alerts.
                    state.feed_cursor = None
                    state.delisted_cursor = None
                    state.next_channel = "feed"
                    for feed_scope in db.query(MetrapiFeedScope).all():
                        feed_scope.cursor = None
                        feed_scope.last_polled_at = None
                        feed_scope.last_error = None
                        db.add(feed_scope)
                    for cursor in db.query(MetrapiSearchCursor).all():
                        cursor.items_cursor = None
                        cursor.items_started = False
                        cursor.seeded = False
                        cursor.last_error = None
                        db.add(cursor)
                    state.last_error = None
                    logger.warning("METRAPI_CURSOR_EXPIRED recovery=full_resync")
                db.add(state)
                db.commit()
            if exc.retry_after:
                time.sleep(min(max(exc.retry_after, 2), 24 * 60 * 60))
        except Exception:
            logger.exception("Worker tick failed")
        elapsed = time.monotonic() - started
        time.sleep(max(0.5, WORKER_TICK_INTERVAL_SECONDS - elapsed))


if __name__ == "__main__":
    main()
