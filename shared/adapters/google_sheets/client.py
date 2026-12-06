"""Unified Google Sheets Apps Script adapter implementing ``SheetPublisherPort``."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from shared.core.publishing.policies import (
    DEFAULT_FACEBOOK_SHEET,
    build_article_sheet_payload,
    build_facebook_sheet_payload,
    resolve_target_sheet_name,
)
from shared.services import sheet_api as _sheet_api

DEFAULT_SHEET_URL = (
    "https://script.google.com/macros/s/"
    "AKfycbyW2cMY-3kh2qUMWwc2Tta8BrqrZY1mZLhDyQ1i8G94J9QX7LCr7LY2Brri54PVWmcC/exec"
)


def save_fb_to_sheet(
    ai_result: dict[str, Any],
    video_url: str,
    source_name: str = "",
    id_tiktok: str = "",
    *,
    sheet_url: str = DEFAULT_SHEET_URL,
) -> dict[str, Any] | None:
    payload = build_facebook_sheet_payload(
        ai_result,
        video_url=video_url,
        source_name=source_name,
        id_tiktok=id_tiktok,
    )
    print(
        "      📊 Ghi Sheet 'facebook': link→A, hook→B+E, script_voice→C, "
        "have_frame→F, title→I, time→K"
    )
    result = _sheet_api.save_idempotent_to_sheet(
        sheet_url,
        payload,
        source_url=video_url,
        channel_id=id_tiktok,
        sheet_name=DEFAULT_FACEBOOK_SHEET,
    )
    if result and result.get("status") == "success":
        print(f"      ✅ Đã ghi Sheet dòng {result.get('row', '?')}")
    else:
        print(f"      ⚠️ Sheet response: {result}")
    return result


def update_fb_finished_time(
    row: int, time_str: str, *, sheet_url: str = DEFAULT_SHEET_URL
) -> bool:
    payload = {
        "action": "update_fb_voice",
        "sheet_name": DEFAULT_FACEBOOK_SHEET,
        "row": int(row),
        "voice_link": time_str,
    }
    result = _sheet_api.safe_post_json(sheet_url, payload)
    return result.get("status") == "success" if result else False


def update_fb_drive_link(
    row: int, drive_link: str, *, sheet_url: str = DEFAULT_SHEET_URL
) -> bool:
    payload = {
        "action": "update_fb_drive",
        "sheet_name": DEFAULT_FACEBOOK_SHEET,
        "row": int(row),
        "drive_link": drive_link,
        "pipeline_status": "uploaded",
        "pipeline_stage": "uploaded",
    }
    result = _sheet_api.safe_post_json(sheet_url, payload)
    return result.get("status") == "success" if result else False


def update_fb_status(
    row: int, status: str, *, sheet_url: str = DEFAULT_SHEET_URL
) -> bool:
    payload = {
        "action": "update_fb_status",
        "sheet_name": DEFAULT_FACEBOOK_SHEET,
        "row": int(row),
        "status": status,
        "pipeline_status": status,
        "pipeline_stage": status,
    }
    result = _sheet_api.safe_post_json(sheet_url, payload)
    return result.get("status") == "success" if result else False


def update_fb_status_m(
    row: int,
    status: str,
    sheet_name: str = DEFAULT_FACEBOOK_SHEET,
    *,
    sheet_url: str = DEFAULT_SHEET_URL,
) -> bool:
    payload = {
        "action": "update_fb_status_m",
        "sheet_name": sheet_name,
        "row": int(row),
        "status": status,
    }
    result = _sheet_api.safe_post_json(sheet_url, payload)
    return result.get("status") == "success" if result else False


def save_article_to_sheet(
    ai_result: dict[str, Any],
    article_url: str,
    id_tiktok: str,
    *,
    sheet_url: str = DEFAULT_SHEET_URL,
) -> dict[str, Any] | None:
    sheet_name = resolve_target_sheet_name(id_tiktok)
    payload = build_article_sheet_payload(
        ai_result,
        article_url=article_url,
        id_tiktok=id_tiktok,
        sheet_name=sheet_name,
    )
    print(f"      📊 Ghi Sheet '{sheet_name}': id_tiktok→N, hook→B+E, voice→C, image_prompts→G")
    result = _sheet_api.save_idempotent_to_sheet(
        sheet_url,
        payload,
        source_url=article_url,
        channel_id=id_tiktok,
        sheet_name=sheet_name,
    )
    if result and result.get("status") == "success":
        print(f"      ✅ Đã ghi Sheet dòng {result.get('row', '?')}")
    else:
        print(f"      ⚠️ Lỗi ghi Sheet: {result}")
    return result


def update_article_drive_link(
    row: int,
    drive_link: str,
    sheet_name: str = "tổng",
    *,
    sheet_url: str = DEFAULT_SHEET_URL,
) -> bool:
    payload = {
        "action": "update_fb_drive",
        "sheet_name": sheet_name,
        "row": int(row),
        "drive_link": drive_link,
        "pipeline_status": "uploaded",
        "pipeline_stage": "uploaded",
    }
    result = _sheet_api.safe_post_json(sheet_url, payload)
    return result.get("status") == "success" if result else False


class GoogleSheetsPublisherAdapter:
    """Implements ``SheetPublisherPort`` across general, facebook, and article tabs."""

    def __init__(self, default_sheet_url: str = DEFAULT_SHEET_URL) -> None:
        self.default_sheet_url = default_sheet_url

    def save_script_row(
        self,
        *,
        ai_result: dict[str, Any],
        source_url: str,
        channel_id: str,
        sheet_name: str = "tổng",
        sheet_url: str = "",
        source_name: str = "",
    ) -> dict[str, Any] | None:
        target_url = sheet_url or self.default_sheet_url
        if sheet_name == DEFAULT_FACEBOOK_SHEET:
            return save_fb_to_sheet(
                ai_result=ai_result,
                video_url=source_url,
                source_name=source_name,
                id_tiktok=channel_id,
                sheet_url=target_url,
            )
        return _sheet_api.save_to_sheet(
            script_url=target_url,
            link=source_url,
            title=ai_result.get("hook", "") or ai_result.get("title_tiktok", "Video Viral"),
            script=ai_result.get("script_voice", ""),
            combined_hints=ai_result.get("hook", ""),
            original_video=source_url,
            title_tiktok=ai_result.get("title_tiktok", ""),
            tiktok_id=channel_id,
            file_path="",
        )

    def update_drive_link(
        self,
        *,
        row: int,
        drive_link: str,
        sheet_name: str = "tổng",
        sheet_url: str = "",
    ) -> bool:
        target_url = sheet_url or self.default_sheet_url
        if sheet_name == DEFAULT_FACEBOOK_SHEET:
            ok = update_fb_drive_link(row, drive_link, sheet_url=target_url)
            if ok:
                update_fb_status(row, "uploaded", sheet_url=target_url)
                update_fb_finished_time(
                    row,
                    datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                    sheet_url=target_url,
                )
            return bool(ok)
        return bool(_sheet_api.update_final_result(target_url, row, drive_link))

    def update_status(
        self,
        *,
        row: int,
        status: str,
        sheet_name: str = "tổng",
    ) -> bool:
        if sheet_name == DEFAULT_FACEBOOK_SHEET:
            return update_fb_status(row, status, sheet_url=self.default_sheet_url)
        return update_fb_status_m(row, status, sheet_name=sheet_name, sheet_url=self.default_sheet_url)
