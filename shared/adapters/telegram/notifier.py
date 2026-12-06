"""Telegram notifier adapter wrapping ``shared.services.tele_reporter``."""

from __future__ import annotations

from typing import Any

from shared.services.tele_reporter import (
    TeleReporter,
    notify_tts_failure,
    notify_tts_recovered,
    send_bot_message,
)


class TelegramNotifierAdapter:
    """Implements ``NotifierPort`` via Telegram Bot API."""

    def send_message(
        self,
        text: str,
        *,
        channel_id: str = "",
        level: str = "info",
        metadata: dict[str, Any] | None = None,
    ) -> bool:
        prefix = f"[{channel_id}] " if channel_id else ""
        try:
            return bool(send_bot_message(f"{prefix}{text}"))
        except Exception:
            return False
