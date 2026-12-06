"""Port interface for operational notifications (Telegram, webhooks)."""

from __future__ import annotations

from typing import Any, Protocol, runtime_checkable


@runtime_checkable
class NotifierPort(Protocol):
    """Sends operational status reports and alerts to operators."""

    def send_message(
        self,
        text: str,
        *,
        channel_id: str = "",
        level: str = "info",
        metadata: dict[str, Any] | None = None,
    ) -> bool: ...
