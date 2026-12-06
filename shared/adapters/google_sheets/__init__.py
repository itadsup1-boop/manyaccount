"""Google Sheets adapter consolidating ``sheet_api``, ``fb_sheet_api``, and ``article_sheet_api``."""

from shared.adapters.google_sheets.client import (
    DEFAULT_SHEET_URL,
    GoogleSheetsPublisherAdapter,
    save_article_to_sheet,
    save_fb_to_sheet,
    update_article_drive_link,
    update_fb_drive_link,
    update_fb_finished_time,
    update_fb_status,
    update_fb_status_m,
)

__all__ = [
    "DEFAULT_SHEET_URL",
    "GoogleSheetsPublisherAdapter",
    "save_article_to_sheet",
    "save_fb_to_sheet",
    "update_article_drive_link",
    "update_fb_drive_link",
    "update_fb_finished_time",
    "update_fb_status",
    "update_fb_status_m",
]
