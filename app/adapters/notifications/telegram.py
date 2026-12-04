"""Bounded notify-only Telegram Bot API transport; never logs credentials."""
from __future__ import annotations

import os
import re
from dataclasses import dataclass
from pathlib import Path

import httpx

from app.adapters.notifications.message import MAX_CHARS, TEAMS, TOKEN


@dataclass(frozen=True, slots=True)
class Delivery:
    state: str
    error: str | None = None
    retry_after: int = 0


class TelegramNotifier:
    def __init__(self, token: str, client: httpx.Client) -> None:
        if TOKEN.fullmatch(token) is None:
            raise ValueError("Invalid bot credential")
        self._token = token
        self._client = client

    def send(self, chat_id: str, message: str, *, silent: bool = False) -> Delivery:
        if not re.fullmatch(r"-?\d{1,20}", chat_id):
            return Delivery("BLOCKED", "invalid_recipient")
        if not message or len(message) > MAX_CHARS or TOKEN.search(message):
            return Delivery("BLOCKED", "unsafe_message")
        try:
            response = self._client.post(
                "https://api.telegram.org/bot" + self._token + "/sendMessage",
                json={"chat_id": chat_id, "text": message, "parse_mode": "HTML",
                      "disable_notification": silent,
                      "link_preview_options": {"is_disabled": True}},
                timeout=10.0, follow_redirects=False,
            )
            if response.status_code == 429:
                try:
                    delay = response.json()["parameters"]["retry_after"]
                    if type(delay) is not int or not 1 <= delay <= 86400:
                        return Delivery("FAILED", "invalid_retry_after")
                except (KeyError, TypeError, ValueError):
                    return Delivery("FAILED", "invalid_retry_after")
                return Delivery("RETRY", "rate_limited", delay)
            if response.status_code >= 500:
                return Delivery("RETRY", "remote_unavailable", 15)
            if response.status_code != 200:
                return Delivery("FAILED", "telegram_rejected")
            data = response.json()
            if (data.get("ok") is not True
                    or type(data.get("result", {}).get("message_id")) is not int):
                return Delivery("RETRY", "unconfirmed_delivery", 15)
            return Delivery("SENT")
        except (httpx.HTTPError, ValueError, AttributeError, TypeError):
            return Delivery("RETRY", "delivery_unconfirmed", 15)


def token_from_env() -> str:
    path = os.getenv("TELEGRAM_BOT_TOKEN_FILE", "")
    return (Path(path).read_text(encoding="utf-8").strip() if path
            else os.getenv("TELEGRAM_BOT_TOKEN", "").strip())


def chat_for_alias(alias: str) -> str:
    if alias in TEAMS:
        return (os.getenv("TELEGRAM_CHAT_ID_" + alias.replace("TEAM-", ""), "").strip()
                or os.getenv("TELEGRAM_CHAT_ID", "").strip())
    if alias == "fallback":
        return os.getenv("TELEGRAM_CHAT_ID", "").strip()
    return ""
