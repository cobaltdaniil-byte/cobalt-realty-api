"""Admin and account endpoints for Metrapi and personal Telegram notifications."""
from __future__ import annotations

import hashlib
import secrets
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo
from functools import lru_cache
from urllib.parse import urlparse
from uuid import UUID

from fastapi import Depends, FastAPI, HTTPException, Query, Request
from fastapi.responses import HTMLResponse
from pydantic import BaseModel, Field
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.database import get_db
from app.integration_models import (
    IntegrationSettings, MetrapiFeedScope, MetrapiSearchCursor, RealtyWorkerState,
    TelegramLink, TelegramLinkToken,
)
from app.metrapi_client import MetrapiClient, MetrapiError, cities_directory, facets_directory, reserve_request_slot
from app.models import DeveloperAPIKey, DeveloperSession, PropertyObject, SavedSearch, SellerEntity, SourceListing, WebUser
from app.secret_store import SecretStoreError, decrypt_secret, encrypt_secret
from app.telegram_client import TelegramBot, TelegramError, build_socks5_url
from app.web import _password_hash, _token_hash, get_current_user

_CITIES_CACHE: tuple[float, list[dict]] | None = None
_FACETS_CACHE: dict[tuple[str | None, str | None, str | None], tuple[float, dict]] = {}


class MetrapiKeyPayload(BaseModel):
    api_key: str = Field(min_length=8, max_length=500)


class TelegramConfigPayload(BaseModel):
    bot_token: str | None = Field(default=None, max_length=500)
    clear_bot_token: bool = False
    proxy_host: str | None = Field(default=None, max_length=253)
    proxy_port: int | None = Field(default=None, ge=1, le=65535)
    proxy_username: str | None = Field(default=None, max_length=200)
    proxy_password: str | None = Field(default=None, max_length=200)
    clear_proxy: bool = False


class SiteUserCreatePayload(BaseModel):
    email: str = Field(min_length=5, max_length=320)
    display_name: str = Field(min_length=1, max_length=100)
    password: str = Field(min_length=10, max_length=200)


def _require_site_admin(user: WebUser = Depends(get_current_user)) -> WebUser:
    if not user.is_admin:
        raise HTTPException(status_code=403, detail="Доступ только администратору.")
    return user


def _settings(db: Session) -> IntegrationSettings:
    value = db.get(IntegrationSettings, 1)
    if value is None:
        value = IntegrationSettings(id=1)
        db.add(value)
        db.commit()
        db.refresh(value)
    return value


def _secret(value: str | None) -> str | None:
    try:
        return decrypt_secret(value)
    except SecretStoreError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc


def _safe_proxy_details(encrypted: str | None) -> dict:
    value = _secret(encrypted)
    if not value:
        return {"configured": False, "host": None, "port": None}
    parsed = urlparse(value)
    return {
        "configured": True,
        "host": parsed.hostname,
        "port": parsed.port,
    }


def _admin_html() -> str:
    return """<!doctype html>
<html lang="ru"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Cobalt Realty — Администрирование</title>
<style>
.admin-wrap{max-width:980px;margin:42px auto;padding:0 20px}.admin-grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(280px,1fr));gap:18px}
.admin-panel{background:#fff;border:1px solid #e6e9ef;border-radius:18px;padding:22px;box-shadow:0 8px 26px rgba(20,33,61,.05)}
.admin-panel h2{margin:0 0 8px}.admin-panel p{color:#667085}.admin-field{display:grid;gap:7px;margin:13px 0}.admin-field input{width:100%;padding:12px;border:1px solid #d5dbe5;border-radius:10px;font:inherit}
.admin-actions{display:flex;gap:10px;flex-wrap:wrap;margin-top:16px}.admin-status{font-size:13px;margin-top:10px;min-height:20px}.admin-status.ok{color:#12805c}.admin-status.bad{color:#b42318}
.admin-list{display:grid;gap:10px}.admin-user{border:1px solid #e6e9ef;padding:12px;border-radius:12px;display:flex;justify-content:space-between;gap:12px;align-items:center}
.admin-header{display:flex;justify-content:space-between;align-items:center;gap:12px;margin-bottom:20px}.admin-muted{font-size:13px;color:#667085}
.admin-wrap{font-family:Inter,ui-sans-serif,system-ui,-apple-system,"Segoe UI",sans-serif;color:#101828;line-height:1.5}
.admin-wrap a{color:#2563eb;text-decoration:none}.admin-wrap a:hover{text-decoration:underline}
.admin-wrap .btn{display:inline-flex;align-items:center;justify-content:center;min-height:40px;padding:9px 15px;border:1px solid #101828;border-radius:10px;background:#101828;color:#fff;font:inherit;font-size:14px;font-weight:600;cursor:pointer;text-decoration:none}
.admin-wrap .btn:hover{filter:brightness(.94)}.admin-wrap .btn:disabled{opacity:.45;cursor:not-allowed}
.admin-wrap .btn.ghost{background:#fff;color:#344054;border-color:#d0d5dd}
.admin-wrap .btn.text-btn{background:transparent;color:#667085;border-color:transparent}
.admin-wrap .admin-field input:focus{outline:2px solid #84adff;border-color:#528bff}
@media(max-width:600px){.admin-wrap{margin:22px auto;padding:0 14px}.admin-header{align-items:flex-start;flex-direction:column}.admin-user{align-items:flex-start;flex-direction:column}}
</style></head><body><main class="admin-wrap"><div class="admin-header"><div><h1>Администрирование</h1><p class="admin-muted">Metrapi · Telegram · пользователи</p></div><a href="/dashboard">Личный кабинет</a></div>
<div id="adminRoot"><section class="admin-panel">Загрузка настроек…</section></div></main><script src="/static/admin.js?v=2"></script></body></html>"""


def register_integration_routes(app: FastAPI) -> None:
    @app.get("/admin", response_class=HTMLResponse, include_in_schema=False)
    def admin_page() -> HTMLResponse:
        return HTMLResponse(_admin_html())

    @app.get("/api/v1/metrapi/cities", tags=["Metrapi"])
    def metrapi_cities() -> dict:
        global _CITIES_CACHE
        import time

        now = time.time()
        if _CITIES_CACHE is None or now - _CITIES_CACHE[0] > 3600:
            try:
                _CITIES_CACHE = (now, cities_directory())
            except Exception as exc:
                raise HTTPException(status_code=502, detail="Не удалось загрузить справочник городских зон Metrapi.") from exc
        return {"items": _CITIES_CACHE[1], "updated_at": _CITIES_CACHE[0]}

    @app.get("/api/v1/metrapi/facets", tags=["Metrapi"])
    def metrapi_facets(
        city_code: str | None = Query(default=None, max_length=120),
        locality: str | None = Query(default=None, max_length=120),
        deal_type: str | None = Query(default=None, pattern="^(sale|rent)$"),
    ) -> dict:
        import time

        key = (city_code, locality, deal_type)
        now = time.time()
        cached = _FACETS_CACHE.get(key)
        if cached is None or now - cached[0] > 1800:
            try:
                payload = facets_directory(city_code, locality, deal_type)
            except Exception as exc:
                raise HTTPException(status_code=502, detail="Не удалось загрузить фильтры Metrapi для выбранной географии.") from exc
            _FACETS_CACHE[key] = (now, payload)
        return {"items": _FACETS_CACHE[key][1], "updated_at": _FACETS_CACHE[key][0]}

    @app.get("/api/v1/admin/integrations/status", tags=["admin integrations"])
    def integration_status(
        _: WebUser = Depends(_require_site_admin),
        db: Session = Depends(get_db),
    ) -> dict:
        settings = _settings(db)
        state = db.get(RealtyWorkerState, 1)
        users = db.query(WebUser).order_by(WebUser.created_at.asc()).all()
        active_search_query = db.query(SavedSearch.id).join(
            WebUser, SavedSearch.user_id == WebUser.id
        ).filter(WebUser.is_active.is_(True))
        active_search_ids = active_search_query.subquery()
        searches = db.query(func.count(active_search_ids.c.id)).scalar() or 0
        active_cursors = db.query(MetrapiSearchCursor).join(
            SavedSearch, MetrapiSearchCursor.saved_search_id == SavedSearch.id
        ).join(WebUser, SavedSearch.user_id == WebUser.id).filter(WebUser.is_active.is_(True))
        seeded = active_cursors.filter(
            MetrapiSearchCursor.seeded.is_(True),
            MetrapiSearchCursor.last_error.is_(None),
        ).count()
        failed_searches = active_cursors.filter(
            MetrapiSearchCursor.last_error.is_not(None)
        ).count()
        feed_scopes = db.query(func.count(MetrapiFeedScope.scope_hash)).scalar() or 0
        feed_scopes_ready = db.query(func.count(MetrapiFeedScope.scope_hash)).filter(
            MetrapiFeedScope.cursor.is_not(None),
            MetrapiFeedScope.last_error.is_(None),
        ).scalar() or 0
        failed_feed_scopes = db.query(func.count(MetrapiFeedScope.scope_hash)).filter(
            MetrapiFeedScope.last_error.is_not(None)
        ).scalar() or 0

        # Dashboard counters use first_seen_at (first time an ad entered our DB),
        # not source publication date or a later refresh of the same listing.
        local_now = datetime.now(ZoneInfo("Europe/Berlin"))
        today_start = local_now.replace(hour=0, minute=0, second=0, microsecond=0).astimezone(timezone.utc)
        tomorrow_start = (local_now.replace(hour=0, minute=0, second=0, microsecond=0)
                          + timedelta(days=1)).astimezone(timezone.utc)
        total_listings = db.query(func.count(SourceListing.id)).scalar() or 0
        active_listings = db.query(func.count(SourceListing.id)).filter(
            SourceListing.status.in_(("active", "reserved"))
        ).scalar() or 0
        new_listings_today = db.query(func.count(SourceListing.id)).filter(
            SourceListing.first_seen_at >= today_start,
            SourceListing.first_seen_at < tomorrow_start,
        ).scalar() or 0
        total_properties = db.query(func.count(PropertyObject.id)).filter(
            PropertyObject.merged_into_id.is_(None)
        ).scalar() or 0
        total_sellers = db.query(func.count(SellerEntity.id)).scalar() or 0
        total_users = db.query(func.count(WebUser.id)).scalar() or 0
        active_users = db.query(func.count(WebUser.id)).filter(WebUser.is_active.is_(True)).scalar() or 0
        admins = db.query(func.count(WebUser.id)).filter(WebUser.is_admin.is_(True)).scalar() or 0
        new_users_today = db.query(func.count(WebUser.id)).filter(
            WebUser.created_at >= today_start,
            WebUser.created_at < tomorrow_start,
        ).scalar() or 0
        enabled_telegram_links = db.query(func.count(TelegramLink.user_id)).filter(
            TelegramLink.enabled.is_(True)
        ).scalar() or 0
        active_api_keys = db.query(func.count(DeveloperAPIKey.id)).filter(
            DeveloperAPIKey.revoked_at.is_(None)
        ).scalar() or 0
        property_types = db.query(
            PropertyObject.property_type, func.count(PropertyObject.id)
        ).filter(PropertyObject.merged_into_id.is_(None)).group_by(
            PropertyObject.property_type
        ).all()
        source_counts = db.query(
            SourceListing.source, func.count(SourceListing.id)
        ).group_by(SourceListing.source).order_by(func.count(SourceListing.id).desc()).all()
        source_new_today = db.query(
            SourceListing.source, func.count(SourceListing.id)
        ).filter(
            SourceListing.first_seen_at >= today_start,
            SourceListing.first_seen_at < tomorrow_start,
        ).group_by(SourceListing.source).order_by(func.count(SourceListing.id).desc()).all()
        recent_rows = db.query(SourceListing, PropertyObject).outerjoin(
            PropertyObject, SourceListing.property_object_id == PropertyObject.id
        ).order_by(SourceListing.first_seen_at.desc()).limit(12).all()
        recent_listings = [{
            "id": str(listing.id),
            "title": listing.title or "Объявление без заголовка",
            "source": listing.source,
            "city": property_obj.city if property_obj else None,
            "district": property_obj.district if property_obj else None,
            "property_type": property_obj.property_type if property_obj else None,
            "price": float(listing.price) if listing.price is not None else None,
            "currency": listing.currency,
            "status": listing.status,
            "first_seen_at": listing.first_seen_at,
            "source_url": listing.source_url,
        } for listing, property_obj in recent_rows]
        return {
            "overview": {
                "total_listings": total_listings,
                "active_listings": active_listings,
                "new_listings_today": new_listings_today,
                "total_properties": total_properties,
                "total_sellers": total_sellers,
                "total_users": total_users,
                "active_users": active_users,
                "admin_users": admins,
                "new_users_today": new_users_today,
                "saved_searches": searches,
                "telegram_users": enabled_telegram_links,
                "active_api_keys": active_api_keys,
                "property_types": [{"type": kind, "count": count} for kind, count in property_types],
                "source_breakdown": [{"source": source, "count": count} for source, count in source_counts],
                "source_new_today": [{"source": source, "count": count} for source, count in source_new_today],
                "recent_listings": recent_listings,
                "timezone": "Europe/Berlin",
            },
            "metrapi_configured": bool(settings.metrapi_key_enc),
            "telegram_bot_configured": bool(settings.telegram_bot_token_enc),
            "telegram_bot_username": settings.telegram_bot_username,
            "telegram_proxy": _safe_proxy_details(settings.telegram_proxy_enc),
            "worker": {
                "feed_ready": feed_scopes > 0 and feed_scopes_ready == feed_scopes,
                "feed_scopes": feed_scopes,
                "feed_scopes_ready": feed_scopes_ready,
                "failed_feed_scopes": failed_feed_scopes,
                "failed_searches": failed_searches,
                "last_worker_at": state.last_worker_at if state else None,
                "last_error": state.last_error if state else None,
                "active_searches": searches,
                "initial_searches_ready": seeded,
            },
            "users": [{"id": str(u.id), "email": u.email, "display_name": u.display_name,
                       "is_active": u.is_active, "is_admin": u.is_admin} for u in users],
        }

    @app.put("/api/v1/admin/integrations/metrapi", tags=["admin integrations"])
    def save_metrapi_key(
        payload: MetrapiKeyPayload,
        _: WebUser = Depends(_require_site_admin),
        db: Session = Depends(get_db),
    ) -> dict:
        value = payload.api_key.strip()
        try:
            encrypted = encrypt_secret(value)
        except SecretStoreError as exc:
            raise HTTPException(status_code=503, detail=str(exc)) from exc
        settings = _settings(db)
        settings.metrapi_key_enc = encrypted
        db.add(settings)
        db.commit()
        return {"saved": True, "key_preview": value[:10] + "••••••••", "secret_returned": False}

    @app.delete("/api/v1/admin/integrations/metrapi", tags=["admin integrations"])
    def clear_metrapi_key(
        _: WebUser = Depends(_require_site_admin),
        db: Session = Depends(get_db),
    ) -> dict:
        settings = _settings(db)
        settings.metrapi_key_enc = None
        db.add(settings)
        db.commit()
        return {"saved": True, "configured": False}

    @app.post("/api/v1/admin/integrations/metrapi/test", tags=["admin integrations"])
    def test_metrapi_key(
        _: WebUser = Depends(_require_site_admin),
        db: Session = Depends(get_db),
    ) -> dict:
        settings = _settings(db)
        key = _secret(settings.metrapi_key_enc)
        if not key:
            raise HTTPException(status_code=409, detail="Сначала сохраните ключ Metrapi.")
        try:
            reserve_request_slot(db)
            result = MetrapiClient(key).test_key()
        except MetrapiError as exc:
            raise HTTPException(status_code=502, detail=str(exc)) from exc
        return {"status": "connected", **result}

    @app.put("/api/v1/admin/integrations/telegram", tags=["admin integrations"])
    def save_telegram_config(
        payload: TelegramConfigPayload,
        _: WebUser = Depends(_require_site_admin),
        db: Session = Depends(get_db),
    ) -> dict:
        settings = _settings(db)
        bot_token_changed = False
        try:
            if payload.clear_bot_token:
                bot_token_changed = bool(settings.telegram_bot_token_enc)
                settings.telegram_bot_token_enc = None
            elif payload.bot_token and payload.bot_token.strip():
                settings.telegram_bot_token_enc = encrypt_secret(payload.bot_token.strip())
                bot_token_changed = True
            if bot_token_changed:
                settings.telegram_bot_username = None
                db.query(TelegramLink).filter(TelegramLink.enabled.is_(True)).update(
                    {"enabled": False}, synchronize_session=False
                )
                db.query(TelegramLinkToken).filter(
                    TelegramLinkToken.used_at.is_(None)
                ).delete(synchronize_session=False)
            if payload.clear_proxy:
                settings.telegram_proxy_enc = None
            elif payload.proxy_host and payload.proxy_port:
                proxy = build_socks5_url(
                    payload.proxy_host.strip(), payload.proxy_port,
                    payload.proxy_username.strip() if payload.proxy_username else None,
                    payload.proxy_password if payload.proxy_username else None,
                )
                settings.telegram_proxy_enc = encrypt_secret(proxy) if proxy else None
            elif payload.proxy_host or payload.proxy_port:
                raise ValueError("Для SOCKS5 нужно указать и адрес, и порт.")
        except (SecretStoreError, ValueError) as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        db.add(settings)
        db.commit()
        return {
            "saved": True,
            "bot_configured": bool(settings.telegram_bot_token_enc),
            "proxy": _safe_proxy_details(settings.telegram_proxy_enc),
            "credentials_returned": False,
        }

    @app.post("/api/v1/admin/integrations/telegram/test", tags=["admin integrations"])
    def test_telegram_config(
        _: WebUser = Depends(_require_site_admin),
        db: Session = Depends(get_db),
    ) -> dict:
        settings = _settings(db)
        token = _secret(settings.telegram_bot_token_enc)
        proxy = _secret(settings.telegram_proxy_enc)
        if not token:
            raise HTTPException(status_code=409, detail="Сначала сохраните Telegram Bot Token.")
        try:
            bot = TelegramBot(token, proxy)
            user = bot.get_me()
        except (TelegramError, ImportError) as exc:
            raise HTTPException(status_code=502, detail=str(exc)) from exc
        settings.telegram_bot_username = user.get("username")
        db.add(settings)
        db.commit()
        return {"status": "connected", "bot_username": user.get("username"), "proxy_enabled": bool(proxy)}

    @app.get("/api/v1/admin/users", tags=["admin users"])
    def admin_list_users(
        _: WebUser = Depends(_require_site_admin),
        db: Session = Depends(get_db),
    ) -> dict:
        users = db.query(WebUser).order_by(WebUser.created_at.asc()).all()
        return {"items": [{"id": str(u.id), "email": u.email, "display_name": u.display_name,
                           "is_active": u.is_active, "is_admin": u.is_admin, "created_at": u.created_at}
                          for u in users], "limit": 2}

    @app.post("/api/v1/admin/users", tags=["admin users"])
    def admin_create_user(
        payload: SiteUserCreatePayload,
        admin: WebUser = Depends(_require_site_admin),
        db: Session = Depends(get_db),
    ) -> dict:
        email = payload.email.strip().lower()
        if "@" not in email or "." not in email.rsplit("@", 1)[-1]:
            raise HTTPException(status_code=422, detail="Укажите корректный e-mail.")
        if db.query(func.lower(WebUser.email)).filter(func.lower(WebUser.email) == email).first():
            raise HTTPException(status_code=409, detail="Пользователь с таким e-mail уже существует.")
        count = db.query(func.count(WebUser.id)).filter(WebUser.is_active.is_(True)).scalar() or 0
        if count >= 2:
            raise HTTPException(status_code=409, detail="Лимит проекта — два активных аккаунта. Сначала отключите или удалите лишний аккаунт.")
        user = WebUser(
            email=email,
            display_name=payload.display_name.strip(),
            password_hash=_password_hash(payload.password),
            is_admin=False,
            is_active=True,
        )
        db.add(user)
        db.commit()
        db.refresh(user)
        return {"item": {"id": str(user.id), "email": user.email, "display_name": user.display_name,
                         "is_active": user.is_active, "is_admin": user.is_admin, "created_at": user.created_at},
                "password_saved": True}

    @app.patch("/api/v1/admin/users/{user_id}", tags=["admin users"])
    def admin_toggle_user(
        user_id: UUID,
        payload: dict,
        admin: WebUser = Depends(_require_site_admin),
        db: Session = Depends(get_db),
    ) -> dict:
        user = db.get(WebUser, user_id)
        if user is None:
            raise HTTPException(status_code=404, detail="Пользователь не найден.")
        if user.is_admin:
            raise HTTPException(status_code=403, detail="Нельзя отключить аккаунт администратора этим действием.")
        if "is_active" not in payload or not isinstance(payload["is_active"], bool):
            raise HTTPException(status_code=422, detail="Ожидается поле is_active: true или false.")
        if payload["is_active"] and not user.is_active:
            active_count = db.query(func.count(WebUser.id)).filter(WebUser.is_active.is_(True)).scalar() or 0
            if active_count >= 2:
                raise HTTPException(status_code=409, detail="Уже заняты оба активных аккаунта.")
        user.is_active = payload["is_active"]
        if not user.is_active:
            db.query(DeveloperSession).filter(
                DeveloperSession.user_id == user.id,
                DeveloperSession.revoked_at.is_(None),
            ).update({"revoked_at": datetime.now(timezone.utc)}, synchronize_session=False)
            link = db.get(TelegramLink, user.id)
            if link:
                link.enabled = False
                db.add(link)
        db.add(user)
        db.commit()
        return {"id": str(user.id), "is_active": user.is_active}

    @app.delete("/api/v1/admin/users/{user_id}", tags=["admin users"])
    def admin_delete_user(
        user_id: UUID,
        admin: WebUser = Depends(_require_site_admin),
        db: Session = Depends(get_db),
    ) -> dict:
        user = db.get(WebUser, user_id)
        if user is None:
            raise HTTPException(status_code=404, detail="Пользователь не найден.")
        if user.is_admin:
            raise HTTPException(status_code=403, detail="Нельзя удалить аккаунт администратора.")
        db.delete(user)
        db.commit()
        return {"deleted": True, "id": str(user_id)}

    @app.get("/api/v1/account/telegram", tags=["Telegram"])
    def telegram_status(
        user: WebUser = Depends(get_current_user),
        db: Session = Depends(get_db),
    ) -> dict:
        link = db.get(TelegramLink, user.id)
        return {"linked": bool(link and link.enabled), "username": link.username if link else None,
                "first_name": link.first_name if link else None,
                "chat_id_preview": (link.chat_id[:3] + "•••") if link else None}

    @app.post("/api/v1/account/telegram/link", tags=["Telegram"])
    def create_telegram_link(
        user: WebUser = Depends(get_current_user),
        db: Session = Depends(get_db),
    ) -> dict:
        settings = _settings(db)
        token = _secret(settings.telegram_bot_token_enc)
        if not token:
            raise HTTPException(status_code=409, detail="Администратор ещё не настроил Telegram-бота.")
        if not settings.telegram_bot_username:
            try:
                bot_user = TelegramBot(token, _secret(settings.telegram_proxy_enc)).get_me()
            except TelegramError as exc:
                raise HTTPException(status_code=502, detail=str(exc)) from exc
            settings.telegram_bot_username = bot_user.get("username")
        db.query(TelegramLinkToken).filter(
            TelegramLinkToken.user_id == user.id,
            TelegramLinkToken.used_at.is_(None),
        ).delete(synchronize_session=False)
        raw = secrets.token_urlsafe(24)
        db.add(TelegramLinkToken(
            token_hash=_token_hash(raw),
            user_id=user.id,
            expires_at=datetime.now(timezone.utc) + timedelta(minutes=20),
        ))
        db.add(settings)
        db.commit()
        return {"url": f"https://t.me/{settings.telegram_bot_username}?start={raw}", "expires_in": 1200}

    @app.delete("/api/v1/account/telegram", tags=["Telegram"])
    def unlink_telegram(
        user: WebUser = Depends(get_current_user),
        db: Session = Depends(get_db),
    ) -> dict:
        link = db.get(TelegramLink, user.id)
        if link:
            db.delete(link)
        db.query(TelegramLinkToken).filter(TelegramLinkToken.user_id == user.id).delete(synchronize_session=False)
        db.commit()
        return {"linked": False}
