"""Admin and account endpoints for Metrapi and personal Telegram notifications."""
from __future__ import annotations

import hashlib
import secrets
import shutil
from pathlib import Path
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo
from functools import lru_cache
from urllib.parse import urlparse
from uuid import UUID

from fastapi import Depends, FastAPI, HTTPException, Query, Request
from fastapi.responses import HTMLResponse, RedirectResponse, Response
from pydantic import BaseModel, Field
from sqlalchemy import func, text
from sqlalchemy.orm import Session

from app.database import get_db
from app.image_cache import cache_stats
from app.integration_models import (
    IntegrationSettings, MetrapiFeedScope, MetrapiSearchCursor, RealtyWorkerState,
    TelegramLink, TelegramLinkToken,
)
from app.metrapi_client import MetrapiClient, MetrapiError, reserve_request_slot
from app.models import DeveloperAPIKey, DeveloperSession, PropertyObject, SavedSearch, SellerEntity, SourceListing, WebUser
from app.secret_store import SecretStoreError, decrypt_secret, encrypt_secret
from app.telegram_client import TelegramBot, TelegramError, build_socks5_url
from app.web import _password_hash, _token_hash, get_current_user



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


def _storage_metrics(db: Session) -> dict:
    """Live storage usage: PostgreSQL size, source URL count, file cache and VDS disk."""
    dialect = db.get_bind().dialect.name
    database_bytes = 0
    source_table_bytes = 0
    if dialect == "postgresql":
        database_bytes = int(db.execute(text("SELECT pg_database_size(current_database())")).scalar() or 0)
        source_table_bytes = int(db.execute(text("SELECT pg_total_relation_size('source_listings')")).scalar() or 0)
    elif dialect == "sqlite":
        database_path = db.execute(text("PRAGMA database_list")).first()
        file_name = database_path[2] if database_path and len(database_path) > 2 else ""
        if file_name and file_name != ":memory:" and Path(file_name).exists():
            database_bytes = Path(file_name).stat().st_size

    photo_length = func.jsonb_array_length(SourceListing.photo_refs) if dialect == "postgresql" else func.json_array_length(SourceListing.photo_refs)
    photo_links = int(db.query(func.coalesce(func.sum(photo_length), 0)).scalar() or 0)
    listings_with_photos = int(db.query(func.count(SourceListing.id)).filter(photo_length > 0).scalar() or 0)
    try:
        cache = cache_stats()
    except OSError:
        cache = {"files": 0, "bytes": 0, "max_bytes": 512 * 1024 * 1024, "ttl_seconds": 604800}
    disk_path = "/var/lib/cobalt-realty"
    try:
        usage = shutil.disk_usage(disk_path if Path(disk_path).exists() else "/")
        disk = {
            "total_bytes": usage.total,
            "used_bytes": usage.used,
            "free_bytes": usage.free,
            "used_percent": round((usage.used / usage.total) * 100, 1) if usage.total else 0,
            "mount_path": disk_path if Path(disk_path).exists() else "/",
        }
    except OSError:
        disk = {"total_bytes": 0, "used_bytes": 0, "free_bytes": 0, "used_percent": 0, "mount_path": "/"}
    return {
        "database": {"bytes": database_bytes, "source_listings_bytes": source_table_bytes, "engine": "PostgreSQL" if dialect == "postgresql" else dialect},
        "photo_links": {"count": photo_links, "listings_with_photos": listings_with_photos, "stored_as": "URL only"},
        "image_cache": cache,
        "disk": disk,
    }


def _admin_html() -> str:
    return """<!doctype html>
<html lang="ru"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<meta name="theme-color" content="#111312">
<title>Cobalt Realty — Control Room</title>
<style>
:root{color-scheme:dark;--bg:#101311;--bg2:#151916;--panel:#1a201c;--panel2:#202722;--line:rgba(222,207,166,.13);--line2:rgba(255,255,255,.075);--gold:#d8bd7c;--gold2:#f0dfb0;--text:#f2f0e9;--muted:#929b91;--green:#91c7a6;--red:#e58f82;--shadow:0 24px 70px rgba(0,0,0,.24)}
*{box-sizing:border-box}html{scroll-behavior:smooth;scroll-padding-top:100px}body{margin:0;background:radial-gradient(ellipse at 75% -10%,rgba(173,143,76,.12),transparent 38%),var(--bg);color:var(--text);font:14px/1.55 Inter,Manrope,ui-sans-serif,system-ui,-apple-system,"Segoe UI",sans-serif}button,input{font:inherit}button,a{-webkit-tap-highlight-color:transparent}a{color:inherit;text-decoration:none}.cr-app{min-height:100vh}.cr-sidebar{position:fixed;inset:0 auto 0 0;width:258px;padding:27px 19px 18px;background:rgba(17,21,18,.96);border-right:1px solid var(--line);display:flex;flex-direction:column;z-index:20;backdrop-filter:blur(20px)}.cr-brand{display:flex;align-items:center;gap:12px;padding:2px 10px 35px}.cr-brand-mark{width:39px;height:39px;display:grid;place-items:center;border:1px solid rgba(216,189,124,.58);border-radius:12px;color:var(--gold2);font-family:Georgia,serif;font-size:23px;background:linear-gradient(145deg,rgba(216,189,124,.19),rgba(216,189,124,.035));box-shadow:inset 0 0 18px rgba(216,189,124,.07)}.cr-brand-name{font-family:Georgia,serif;font-size:18px;letter-spacing:.11em}.cr-brand-sub{font-size:9px;letter-spacing:.24em;color:var(--gold);text-transform:uppercase;margin-top:1px}.cr-side-label{padding:0 12px 10px;color:#667168;font-size:9px;letter-spacing:.2em;text-transform:uppercase}.cr-nav{display:grid;gap:5px}.cr-nav a{height:44px;display:flex;align-items:center;gap:13px;padding:0 13px;border:1px solid transparent;border-radius:11px;color:#a8b0a7;transition:.18s ease;font-size:12px}.cr-nav a:hover,.cr-nav a.active{background:linear-gradient(90deg,rgba(216,189,124,.13),rgba(216,189,124,.035));border-color:rgba(216,189,124,.12);color:var(--gold2)}.cr-nav .nav-icon{width:18px;text-align:center;color:var(--gold);font-size:15px}.cr-sidebar-spacer{flex:1}.cr-server-card{padding:14px;margin:12px 2px 16px;border:1px solid var(--line);border-radius:13px;background:linear-gradient(145deg,rgba(216,189,124,.075),rgba(255,255,255,.015))}.cr-server-top{display:flex;align-items:center;justify-content:space-between;font-size:10px;color:#c7c9bd}.cr-server-dot{width:7px;height:7px;border-radius:50%;background:var(--green);box-shadow:0 0 10px rgba(145,199,166,.7)}.cr-server-value{font-size:11px;color:var(--gold2);margin-top:7px;letter-spacing:.05em}.cr-server-caption{font-size:10px;color:var(--muted);margin-top:2px}.cr-sidebar-bottom{display:flex;gap:10px;align-items:center;padding:12px 8px 0;border-top:1px solid var(--line2)}.cr-avatar{width:34px;height:34px;border-radius:50%;display:grid;place-items:center;background:linear-gradient(135deg,#d9c18a,#887044);color:#171a16;font-family:Georgia,serif;font-size:16px}.cr-admin-meta{min-width:0;flex:1}.cr-admin-name{font-size:11px;font-weight:600;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}.cr-admin-role{font-size:9px;color:var(--gold);letter-spacing:.15em;text-transform:uppercase}.cr-workspace{margin-left:258px;min-height:100vh}.cr-topbar{position:sticky;top:0;z-index:10;height:76px;padding:0 42px;display:flex;align-items:center;justify-content:space-between;border-bottom:1px solid var(--line2);background:rgba(16,19,17,.83);backdrop-filter:blur(20px)}.cr-eyebrow{font-size:9px;color:var(--gold);letter-spacing:.24em;text-transform:uppercase}.cr-top-title{font-family:Georgia,serif;font-size:18px;letter-spacing:.025em;margin-top:1px}.cr-top-actions{display:flex;align-items:center;gap:10px}.cr-pill{display:inline-flex;align-items:center;gap:7px;padding:7px 10px;border:1px solid var(--line);border-radius:99px;color:#bbc4b9;font-size:10px}.cr-main{max-width:1600px;margin:0 auto;padding:32px 42px 60px}.cr-hero{position:relative;overflow:hidden;min-height:182px;padding:29px 33px;border:1px solid rgba(216,189,124,.23);border-radius:19px;background:radial-gradient(ellipse at 82% 25%,rgba(216,189,124,.19),transparent 32%),linear-gradient(115deg,#222921,#181e19 57%,#28271f);box-shadow:var(--shadow)}.cr-hero:after{content:"C";position:absolute;right:9%;top:-65px;font:240px/1 Georgia,serif;color:rgba(216,189,124,.055);pointer-events:none}.cr-hero-tag{color:var(--gold);font-size:9px;letter-spacing:.25em;text-transform:uppercase}.cr-hero h1{position:relative;z-index:1;margin:13px 0 7px;font:32px/1.15 Georgia,serif;font-weight:400;letter-spacing:.015em}.cr-hero p{position:relative;z-index:1;margin:0;color:#aab2a8;font-size:12px;max-width:540px}.cr-hero-foot{display:flex;align-items:center;gap:14px;margin-top:21px;color:#b9c1b6;font-size:10px}.cr-hero-line{height:1px;width:30px;background:var(--gold)}.cr-section{margin-top:29px;scroll-margin-top:100px}.cr-section-head{display:flex;align-items:flex-end;justify-content:space-between;gap:20px;margin-bottom:14px}.cr-section-kicker{color:var(--gold);font-size:9px;letter-spacing:.22em;text-transform:uppercase}.cr-section-title{font:23px/1.2 Georgia,serif;font-weight:400;margin:4px 0 0}.cr-section-note{font-size:10px;color:var(--muted)}.cr-kpis{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:13px}.cr-kpi{position:relative;overflow:hidden;min-height:136px;padding:17px 18px;border:1px solid var(--line);border-radius:15px;background:linear-gradient(145deg,rgba(34,42,36,.94),rgba(25,31,27,.96));box-shadow:0 10px 30px rgba(0,0,0,.1)}.cr-kpi:after{content:"";position:absolute;width:100px;height:100px;right:-36px;bottom:-49px;border:1px solid rgba(216,189,124,.13);border-radius:50%;box-shadow:0 0 0 13px rgba(216,189,124,.025),0 0 0 27px rgba(216,189,124,.018)}.cr-kpi-top{display:flex;justify-content:space-between;align-items:center;color:#aab3a8;font-size:10px}.cr-kpi-icon{color:var(--gold);font-size:16px}.cr-kpi-value{font:32px/1 Georgia,serif;margin:18px 0 8px;color:#f2ead8;letter-spacing:.015em}.cr-kpi-foot{font-size:10px;color:#8f9b90}.cr-kpi-foot strong{font-weight:500;color:var(--gold2)}.cr-overview-grid{display:grid;grid-template-columns:minmax(0,1.55fr) minmax(290px,.85fr);gap:14px}.cr-card{border:1px solid var(--line);border-radius:16px;background:linear-gradient(145deg,rgba(30,37,32,.96),rgba(23,28,25,.96));box-shadow:0 12px 32px rgba(0,0,0,.12);overflow:hidden}.cr-card-head{display:flex;align-items:center;justify-content:space-between;padding:17px 19px;border-bottom:1px solid var(--line2)}.cr-card-title{font:17px Georgia,serif}.cr-card-sub{font-size:10px;color:var(--muted);margin-top:3px}.cr-card-body{padding:17px 19px}.cr-source-row{display:grid;grid-template-columns:86px minmax(80px,1fr) 55px;gap:10px;align-items:center;margin:14px 0}.cr-source-name{font-size:10px;color:#d5d9d0;text-transform:capitalize}.cr-bar{height:6px;border-radius:20px;background:#303a32;overflow:hidden}.cr-bar>span{display:block;height:100%;border-radius:20px;background:linear-gradient(90deg,#9b8150,#e3cf9b)}.cr-source-count{text-align:right;font-size:10px;color:var(--gold2);font-variant-numeric:tabular-nums}.cr-health-list{display:grid;gap:0}.cr-health-row{display:flex;align-items:center;justify-content:space-between;gap:12px;padding:13px 0;border-bottom:1px solid var(--line2)}.cr-health-row:last-child{border-bottom:0}.cr-health-name{font-size:11px;color:#d6dbd2}.cr-health-detail{font-size:9px;color:var(--muted);margin-top:2px}.cr-status{display:inline-flex;align-items:center;gap:6px;font-size:9px;white-space:nowrap}.cr-status:before{content:"";width:6px;height:6px;border-radius:50%;background:var(--green)}.cr-status.bad{color:var(--red)}.cr-status.bad:before{background:var(--red)}.cr-table-wrap{overflow:auto}.cr-table{width:100%;border-collapse:collapse;min-width:650px}.cr-table th{padding:11px 15px;text-align:left;color:#768278;font-size:9px;letter-spacing:.13em;text-transform:uppercase;font-weight:500;border-bottom:1px solid var(--line)}.cr-table td{padding:13px 15px;border-bottom:1px solid var(--line2);font-size:10px;color:#cbd2c8}.cr-table tr:last-child td{border-bottom:0}.cr-table-title{font-size:11px;color:#f1eee4;font-weight:500}.cr-table-sub{font-size:9px;color:#778277;margin-top:3px}.cr-source-tag{display:inline-block;padding:4px 8px;border:1px solid var(--line);border-radius:20px;color:var(--gold2);font-size:9px;text-transform:capitalize}.cr-price{font-variant-numeric:tabular-nums;white-space:nowrap;color:#e3d2a7!important}.cr-empty{padding:22px;text-align:center;color:var(--muted);font-size:11px}.cr-users-grid{display:grid;grid-template-columns:minmax(0,1fr) minmax(280px,.7fr);gap:14px}.cr-user-row{display:flex;align-items:center;gap:11px;padding:12px 0;border-bottom:1px solid var(--line2)}.cr-user-row:last-child{border-bottom:0}.cr-user-avatar{width:31px;height:31px;border-radius:50%;display:grid;place-items:center;background:#333d33;border:1px solid var(--line);color:var(--gold2);font:14px Georgia,serif}.cr-user-main{flex:1;min-width:0}.cr-user-title{font-size:11px;color:#eee9dc}.cr-user-email{font-size:9px;color:var(--muted);overflow:hidden;text-overflow:ellipsis}.cr-user-actions{display:flex;gap:5px}.cr-settings-grid{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:14px}.cr-field{display:grid;gap:7px;margin:12px 0;color:#b9c1b7;font-size:10px}.cr-field input{width:100%;height:42px;padding:0 12px;border:1px solid rgba(216,189,124,.16);border-radius:9px;background:#111713;color:var(--text);outline:none}.cr-field input:focus{border-color:rgba(216,189,124,.68);box-shadow:0 0 0 3px rgba(216,189,124,.08)}.cr-field input::placeholder{color:#667168}.cr-actions{display:flex;flex-wrap:wrap;gap:8px;margin-top:14px}.cr-btn{display:inline-flex;align-items:center;justify-content:center;gap:8px;min-height:37px;padding:8px 13px;border:1px solid rgba(216,189,124,.35);border-radius:9px;background:linear-gradient(135deg,#d6bd82,#b6995f);color:#1b2019;font-size:10px;font-weight:650;cursor:pointer;transition:.18s}.cr-btn:hover{filter:brightness(1.08);transform:translateY(-1px)}.cr-btn:disabled{opacity:.42;cursor:not-allowed;transform:none}.cr-btn.secondary{background:rgba(255,255,255,.025);color:#d8ddcf;border-color:var(--line)}.cr-btn.danger{background:rgba(170,75,64,.1);color:#e6a196;border-color:rgba(229,143,130,.22)}.cr-btn.small{min-height:29px;padding:5px 9px;font-size:9px}.cr-status-line{min-height:18px;margin-top:8px;font-size:10px;color:var(--muted)}.cr-status-line.ok{color:var(--green)}.cr-status-line.bad{color:var(--red)}.cr-footer{padding:22px 0 3px;border-top:1px solid var(--line2);margin-top:35px;color:#68746a;font-size:9px;display:flex;justify-content:space-between;gap:14px}.cr-mobile-menu{display:none}.cr-mobile-logout{display:none}.cr-loading{padding:35px;border:1px solid var(--line);border-radius:15px;color:var(--muted)}
@media(max-width:1120px){.cr-sidebar{width:220px}.cr-workspace{margin-left:220px}.cr-main{padding:25px 24px}.cr-topbar{padding:0 24px}.cr-kpis{grid-template-columns:repeat(2,minmax(0,1fr))}}
@media(max-width:800px){.cr-sidebar{position:relative;width:auto;height:auto;inset:auto;padding:13px 16px;border-right:0;border-bottom:1px solid var(--line);display:block}.cr-brand{padding:0}.cr-side-label,.cr-nav,.cr-server-card,.cr-sidebar-bottom{display:none}.cr-workspace{margin-left:0}.cr-topbar{height:62px;padding:0 17px}.cr-main{padding:18px 15px 40px}.cr-hero{padding:23px 21px;min-height:170px}.cr-hero h1{font-size:27px}.cr-hero:after{right:-2%;font-size:170px;top:-35px}.cr-overview-grid,.cr-users-grid,.cr-settings-grid{grid-template-columns:1fr}.cr-section-title{font-size:21px}.cr-kpis{gap:9px}.cr-kpi{min-height:128px;padding:14px}.cr-kpi-value{font-size:28px}.cr-pill.hide-mobile{display:none}.cr-footer{flex-direction:column}.cr-brand-sub{font-size:8px}.cr-mobile-logout{display:inline-flex!important}}
@media(max-width:420px){.cr-kpis{grid-template-columns:1fr 1fr}.cr-kpi-value{font-size:25px}.cr-kpi-top{font-size:9px}.cr-hero h1{font-size:24px}.cr-top-title{font-size:16px}}
</style></head><body>
<div class="cr-app">
<aside class="cr-sidebar">
  <a class="cr-brand" href="/admin"><span class="cr-brand-mark">C</span><span><span class="cr-brand-name">COBALT</span><span class="cr-brand-sub">REALTY · CONTROL</span></span></a>
  <div class="cr-side-label">Управление</div>
  <nav class="cr-nav">
    <a class="active" href="#overview"><span class="nav-icon">◈</span>Обзор</a>
    <a href="#catalog"><span class="nav-icon">▤</span>База объявлений</a>
    <a href="#storage"><span class="nav-icon">▣</span>Хранилище</a>
    <a href="#users"><span class="nav-icon">♙</span>Пользователи</a>
    <a href="#integrations"><span class="nav-icon">⌘</span>Интеграции</a>
    <a href="#system"><span class="nav-icon">◉</span>Система</a>
  </nav>
  <div class="cr-sidebar-spacer"></div>
  <div class="cr-server-card"><div class="cr-server-top"><span>СОСТОЯНИЕ СЕРВЕРА</span><span class="cr-server-dot"></span></div><div class="cr-server-value" id="sidebarServerStatus">ПРОВЕРКА…</div><div class="cr-server-caption">VDS · PostgreSQL · API</div></div>
  <div class="cr-sidebar-bottom"><div class="cr-avatar" id="sidebarAvatar">C</div><div class="cr-admin-meta"><div class="cr-admin-name" id="sidebarAdminName">Администратор</div><div class="cr-admin-role">System administrator</div></div><button class="cr-btn secondary small logout-action" type="button" title="Выйти">Выйти</button></div>
</aside>
<main class="cr-workspace">
  <header class="cr-topbar"><div><div class="cr-eyebrow">COBALT REALTY / CONTROL ROOM</div><div class="cr-top-title">Панель управления</div></div><div class="cr-top-actions"><span class="cr-pill hide-mobile" id="todayLabel">Европа / Берлин</span><span class="cr-pill hide-mobile"><span class="cr-server-dot"></span> LIVE</span><button class="cr-btn secondary" id="refreshBtn" type="button">↻ Обновить</button><button class="cr-btn secondary cr-mobile-logout logout-action" type="button">Выйти</button></div></header>
  <div class="cr-main"><div id="adminRoot"><section class="cr-loading">Загружаем данные системы…</section></div></div>
</main></div>
<script src="/static/admin.js?v=5"></script></body></html>"""


def register_integration_routes(app: FastAPI) -> None:
    @app.get("/admin", response_class=HTMLResponse, include_in_schema=False)
    def admin_page(
        request: Request,
        db: Session = Depends(get_db),
    ) -> Response:
        try:
            user = get_current_user(request, db)
        except HTTPException as exc:
            if exc.status_code == 401:
                return RedirectResponse("/admin/login", status_code=303)
            raise
        if not user.is_admin:
            return RedirectResponse("/login", status_code=303)
        return HTMLResponse(_admin_html())

    @app.get("/api/v1/catalog/facets", tags=["web catalog"], dependencies=[Depends(get_current_user)])
    @app.get("/api/v1/metrapi/facets", tags=["web catalog"], dependencies=[Depends(get_current_user)])
    def catalog_facets(
        locality: str | None = Query(default=None, max_length=120),
        deal_type: str | None = Query(default=None, pattern="^(sale|rent)$"),
        db: Session = Depends(get_db),
    ) -> dict:
        """Build filter suggestions from persisted listings; never call Metrapi here."""
        query = db.query(SourceListing).join(
            PropertyObject, SourceListing.property_object_id == PropertyObject.id
        ).filter(PropertyObject.merged_into_id.is_(None))
        if locality:
            query = query.filter(PropertyObject.city == locality.strip())
        if deal_type:
            query = query.filter(SourceListing.deal_type == deal_type)

        def options(expression):
            rows = (
                query.with_entities(expression.label("value"), func.count(SourceListing.id).label("count"))
                .filter(expression.isnot(None), expression != "")
                .group_by(expression)
                .order_by(func.count(SourceListing.id).desc(), expression.asc())
                .limit(100)
                .all()
            )
            return [{"value": str(value), "count": int(count or 0)} for value, count in rows]

        return {
            "items": {
                "districts": options(PropertyObject.district),
                "metros": options(SourceListing.raw_attributes["metro"].as_string()),
                "microdistricts": options(SourceListing.raw_attributes["microdistrict"].as_string()),
                "land_statuses": options(SourceListing.raw_attributes["land_status"].as_string()),
                "mcd": options(SourceListing.raw_attributes["mcd"].as_string()),
            },
            "updated_at": datetime.now(timezone.utc).isoformat(),
            "source": "local_database",
        }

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
            "storage": _storage_metrics(db),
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
