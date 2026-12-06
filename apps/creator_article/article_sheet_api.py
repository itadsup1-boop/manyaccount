#!/usr/bin/env python3
"""Strangler compatibility shim delegating to ``shared.adapters.google_sheets.client``."""

from __future__ import annotations

import os
import sys
from typing import Any

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)

from shared.adapters.google_sheets import client as _sheets

SHEET_URL = _sheets.DEFAULT_SHEET_URL


def save_article_to_sheet(
    ai_result: dict, article_url: str, id_tiktok: str
) -> dict[str, Any] | None:
    return _sheets.save_article_to_sheet(
        ai_result, article_url=article_url, id_tiktok=id_tiktok, sheet_url=SHEET_URL
    )


def update_article_drive_link(row: int, drive_link: str, sheet_name: str = "tổng") -> bool:
    return _sheets.update_article_drive_link(
        row, drive_link, sheet_name=sheet_name, sheet_url=SHEET_URL
    )


__all__ = [
    "SHEET_URL",
    "save_article_to_sheet",
    "update_article_drive_link",
]
