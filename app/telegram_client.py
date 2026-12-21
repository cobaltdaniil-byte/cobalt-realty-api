"""Telegram Bot API transport with optional SOCKS5 support."""
from __future__ import annotations

from typing import Any
from urllib.parse import quote

import httpx


class TelegramError(RuntimeError):
    pass


def build_socks5_url(host: str | None, port: int | None, username: str | None = None, password: str | None = None) -> str | None:
    if not host and not port:
        return None
    if not host or not port or not (1 <= int(port) <= 65535):
        raise ValueError("Для SOCKS5 укажите корректные адрес и порт.")
    if any(ch in host for ch in "/?#@"):
        raise ValueError("Некорректный адрес SOCKS5-прокси.")
    auth = ""
    if username:
        auth = quote(username, safe="") + ":" + quote(password or "", safe="") + "@"
    return f"socks5h://{auth}{host}:{int(port)}"


class TelegramBot:
    def __init__(self, token: str, proxy_url: str | None = None):
        self.token = token.strip()
        self.proxy_url = proxy_url or None
        if not self.token:
            raise TelegramError("Telegram Bot Token не настроен.")

    def call(self, method: str, payload: dict[str, Any] | None = None) -> dict[str, Any]:
        url = f"https://api.telegram.org/bot{self.token}/{method}"
        try:
            with httpx.Client(
                timeout=httpx.Timeout(25.0, connect=10.0),
                proxy=self.proxy_url,
                trust_env=False,
            ) as client:
                response = client.post(url, json=payload or {})
                response.raise_for_status()
                result = response.json()
        except (httpx.HTTPError, ValueError) as exc:
            raise TelegramError(f"Не удалось связаться с Telegram Bot API: {type(exc).__name__}.") from exc
        if not isinstance(result, dict) or not result.get("ok"):
            detail = result.get("description", "Telegram вернул ошибку") if isinstance(result, dict) else "Некорректный ответ Telegram"
            raise TelegramError(str(detail)[:300])
        return result

    def get_me(self) -> dict[str, Any]:
        result = self.call("getMe")
        user = result.get("result") or {}
        if not user.get("username"):
            raise TelegramError("У бота отсутствует username.")
        return user

    def get_updates(self, offset: int | None) -> list[dict[str, Any]]:
        payload: dict[str, Any] = {"timeout": 0, "allowed_updates": ["message"]}
        if offset is not None:
            payload["offset"] = offset
        return self.call("getUpdates", payload).get("result", [])

    def send_message(self, chat_id: str | int, text: str) -> None:
        self.call("sendMessage", {
            "chat_id": chat_id,
            "text": text[:3900],
            "parse_mode": "HTML",
            "disable_web_page_preview": False,
        })
