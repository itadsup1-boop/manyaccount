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


def save_fb_to_sheet(
    ai_result: dict, video_url: str, source_name: str = "", id_tiktok: str = ""
) -> dict[str, Any] | None:
    return _sheets.save_fb_to_sheet(
        ai_result,
        video_url=video_url,
        source_name=source_name,
        id_tiktok=id_tiktok,
        sheet_url=SHEET_URL,
    )


def update_fb_finished_time(row: int, time_str: str) -> bool:
    return _sheets.update_fb_finished_time(row, time_str, sheet_url=SHEET_URL)


def update_fb_drive_link(row: int, drive_link: str) -> bool:
    return _sheets.update_fb_drive_link(row, drive_link, sheet_url=SHEET_URL)


def update_fb_status(row: int, status: str) -> bool:
    return _sheets.update_fb_status(row, status, sheet_url=SHEET_URL)


def update_fb_status_m(row: int, status: str, sheet_name: str = "facebook") -> bool:
    return _sheets.update_fb_status_m(row, status, sheet_name=sheet_name, sheet_url=SHEET_URL)


__all__ = [
    "SHEET_URL",
    "save_fb_to_sheet",
    "update_fb_drive_link",
    "update_fb_finished_time",
    "update_fb_status",
    "update_fb_status_m",
]
