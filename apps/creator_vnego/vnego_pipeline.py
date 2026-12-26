"""Autonomous VNE-GO pipeline: crawl today's videos -> 4-layer dedup -> download HD ->
Whisper + auto-route into the right channel -> render & push to Drive/Sheet via shared FB engine.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
from datetime import datetime
from typing import Any

APP_DIR = os.path.dirname(os.path.abspath(__file__))
PROJECT_ROOT = os.path.dirname(os.path.dirname(APP_DIR))
FB_APP_DIR = os.path.join(PROJECT_ROOT, "apps", "creator_facebook")
for _p in (PROJECT_ROOT, FB_APP_DIR):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from apps.creator_vnego.channel_router import route_vnego_video
from apps.creator_vnego.config import (
    TEMP_DIR,
    VN_TZ,
    is_vnego_seen,
    load_vnego_config,
    record_vnego_history,
)
from apps.creator_vnego.dt360_crawler import crawl_dt360_feed
from apps.creator_vnego.tuoitre_crawler import crawl_tuoitre_video_feed
from apps.creator_vnego.vnego_crawler import crawl_vnego_feeds
from apps.creator_vnego.vnego_downloader import download_vnego_video
from shared.core.editorial.domestic_scope import evaluate_domestic_life_scope
from shared.core.story_dedup import check_duplicate_story
from shared.core.video_vector_dedup import check_duplicate_video_vector
from shared.modules.whisper_transcriber import extract_transcript_from_media


def _resolve_channel_source_dict(channel_id: str, item: dict[str, Any], edit_mode: str) -> dict[str, Any]:
    """Build a channel-configured source dict compatible with `FacebookPipeline._process_one_video`."""
    ch_dir = os.path.join(PROJECT_ROOT, "assets", "channels", channel_id)
    intro_frame = os.path.join(ch_dir, "frame_intro.png")
    content_frame = os.path.join(ch_dir, "frame_content.png")
    font_path = os.path.join(PROJECT_ROOT, "assets", "font", "RobotoCondensed-Bold.ttf")

    ch_cfg: dict[str, Any] = {}
    cfg_path = os.path.join(ch_dir, "config.json")
    if os.path.exists(cfg_path):
        try:
            with open(cfg_path, "r", encoding="utf-8") as fh:
                ch_cfg = json.load(fh)
        except Exception:
            ch_cfg = {}

    font_name = str(ch_cfg.get("text_font") or "").strip()
    if font_name:
        cand_font = os.path.join(PROJECT_ROOT, "assets", "font", font_name)
        if os.path.exists(cand_font):
            font_path = cand_font

    # Map VNE-GO edit_mode to FBNewsPipeline edit_mode:
    # - "intro_frame_body_clean_ai_voice" -> Intro có Frame + Body video gốc sạch ghép Voice Script AI
    # - "hook_then_original"              -> Intro có Frame + Body video gốc giữ tiếng gốc
    # - "auto" / "full_ai_voiceover"      -> Full Frame + Full Voice AI (có fallback thiếu dữ liệu)
    if edit_mode == "intro_frame_body_clean_ai_voice":
        fb_edit_mode = "intro_frame_body_clean_ai_voice"
    elif edit_mode == "hook_then_original":
        fb_edit_mode = "hook_then_original"
    else:
        fb_edit_mode = ""

    portal = str(item.get("source_portal") or "vnego")
    portal_label = str(
        item.get("source_label")
        or (
            "Dân Trí DT360"
            if portal == "dantri_dt360"
            else ("Tuổi Trẻ Video" if portal == "tuoitre_video" else "VNE-GO")
        )
    )
    return {
        "id": f"{portal}_{channel_id}",
        "source_type": "vnego",
        "source_portal": portal,
        "source_name": f"{portal_label} ({item.get('category') or item.get('feed_slug') or portal_label})",
        "source_url": item.get("url") or "https://vnexpress.net/vne-go",
        "id_tiktok": channel_id,
        "target_channels": [channel_id],
        "sheet_type": "tong",
        "edit_mode": fb_edit_mode,
        "title_frame_path": intro_frame if os.path.exists(intro_frame) else "",
        "content_frame_path": content_frame if os.path.exists(content_frame) else "",
        "font_path": font_path,
        "extra_content": "",
        "hide_chrome": False,
        "is_telegram_bot": False,
    }


def _crawl_enabled_news_sources(cfg: dict[str, Any], *, max_items_each: int = 35) -> list[dict[str, Any]]:
    """Crawl all enabled newspaper video portals (VnExpress VNE-GO + Dân Trí DT360 + Tuổi Trẻ Video)."""
    enabled_sources = cfg.get("enabled_sources") or ["vnego", "dantri_dt360", "tuoitre_video"]
    max_age_days = int(cfg.get("max_age_days", 0) or 0)
    only_today = bool(cfg.get("only_today", True)) and max_age_days == 0
    min_dur = int(cfg.get("min_duration_sec", 12))
    max_dur = int(cfg.get("max_duration_sec", 240))
    all_items: list[dict[str, Any]] = []

    if "dantri_dt360" in enabled_sources:
        try:
            dt_items = crawl_dt360_feed(
                only_today=only_today,
                max_age_days=max_age_days,
                min_duration_sec=min_dur,
                max_duration_sec=max_dur,
                max_items=max_items_each,
                max_pages=max(4, min(12, max_age_days * 2 + 2)),
            )
            all_items.extend(dt_items)
        except Exception as err:
            print(f"   ⚠️ Lỗi quét Dân Trí DT360: {err}")

    if "tuoitre_video" in enabled_sources:
        try:
            tt_items = crawl_tuoitre_video_feed(
                only_today=only_today,
                max_age_days=max_age_days,
                min_duration_sec=min_dur,
                max_duration_sec=max_dur,
                max_items=max_items_each,
            )
            all_items.extend(tt_items)
        except Exception as err:
            print(f"   ⚠️ Lỗi quét Tuổi Trẻ Video: {err}")

    if "vnego" in enabled_sources:
        try:
            vne_items = crawl_vnego_feeds(
                categories=cfg.get("enabled_categories"),
                max_scrolls_per_feed=int(cfg.get("max_scrolls_per_feed", 8)),
                only_today=only_today,
                max_age_days=max_age_days,
                min_duration_sec=min_dur,
                max_duration_sec=max_dur,
                max_items=max_items_each,
            )
            all_items.extend(vne_items)
        except Exception as err:
            print(f"   ⚠️ Lỗi quét VnExpress VNE-GO: {err}")

    all_items.sort(key=lambda x: (x.get("age_hours") is None, x.get("age_hours") or 999.0))
    return all_items


def preview_vnego_candidates(config: dict[str, Any] | None = None) -> list[dict[str, Any]]:
    """Crawl enabled newspaper video portals and run pre-check + channel routing WITHOUT rendering."""
    cfg = config or load_vnego_config()
    items = _crawl_enabled_news_sources(cfg, max_items_each=max(30, int(cfg.get("max_videos_per_run", 5)) * 3))
    results: list[dict[str, Any]] = []
    for item in items:
        seen = is_vnego_seen(item.get("vid", ""), item.get("aid", ""), item.get("url", ""))
        desc = str(item.get("description") or "").strip()
        scope_dec = evaluate_domestic_life_scope(
            title=item.get("title", ""),
            description=desc,
            category=item.get("category", ""),
            url=item.get("url", ""),
            source_type="vnego",
            stage="preview",
        )
        story_dup = check_duplicate_story(
            title=item.get("title", ""),
            body=desc or item.get("title", ""),
            url=item.get("url", ""),
        )
        route = route_vnego_video(
            title=item.get("title", ""),
            category=item.get("category", ""),
            description=desc,
            enabled_channels=cfg.get("enabled_channels"),
            use_ai=bool(cfg.get("use_ai_router", True)),
        )
        status = "ready"
        skip_reason = ""
        if seen:
            status = "already_done"
            skip_reason = "Đã xử lý trước đó trong lịch sử VNE-GO"
        elif not scope_dec.passed:
            status = "scope_review" if scope_dec.decision == "REVIEW" else "scope_rejected"
            skip_reason = scope_dec.reason
        elif story_dup.is_duplicate:
            status = "duplicate_story"
            skip_reason = f"Trùng tin với bài đã làm: {story_dup.matched_title[:70]}"
        elif route.get("should_skip"):
            status = "skip"
            skip_reason = route.get("reason", "Nội dung không phù hợp")

        results.append(
            {
                **item,
                "status": status,
                "skip_reason": skip_reason,
                "scope_decision": scope_dec.to_dict(),
                "routed_channel": "" if not scope_dec.passed else route.get("channel_id", ""),
                "route_confidence": route.get("confidence", 0.0),
                "route_method": route.get("method", ""),
                "route_reason": scope_dec.reason if not scope_dec.passed else route.get("reason", ""),
            }
        )
    return results


def run_vnego_once(config: dict[str, Any] | None = None) -> dict[str, Any]:
    """Run one full crawl -> dedup -> download -> Whisper -> route -> render -> upload cycle."""
    cfg = config or load_vnego_config()
    max_age_days = int(cfg.get("max_age_days", 0) or 0)
    window_label = f"{max_age_days} ngày gần nhất" if max_age_days > 0 else ("chỉ hôm nay" if cfg.get("only_today") else "không giới hạn")
    print("=" * 68)
    print(f"🚀 [VIDEO NHÀ BÁO] BẮT ĐẦU QUÉT ({datetime.now(VN_TZ).strftime('%H:%M %d/%m/%Y')})")
    print(f"   📰 Nguồn đang bật: {', '.join(cfg.get('enabled_sources', ['vnego', 'dantri_dt360']))}")
    print(f"   📂 Chuyên mục VNE-GO: {', '.join(cfg.get('enabled_categories', []))}")
    print(f"   🎯 Kênh nhận bài: {', '.join(cfg.get('enabled_channels', []))}")
    print(f"   🎬 Kiểu edit: {cfg.get('edit_mode')} | 🕒 Phạm vi: {window_label} | Độ dài: {cfg.get('min_duration_sec')}s–{cfg.get('max_duration_sec')}s")
    print("=" * 68)

    items = _crawl_enabled_news_sources(cfg, max_items_each=max(35, int(cfg.get("max_videos_per_run", 5)) * 4))
    print(f"📦 [VIDEO NHÀ BÁO] Tìm thấy {len(items)} video hợp lệ ({window_label}).")

    if not items:
        return {"found": 0, "processed": 0, "success": 0, "skipped": 0, "failed": 0}

    from apps.creator_facebook.fb_pipeline import FBNewsPipeline

    fb_engine = FBNewsPipeline()
    max_per_run = int(cfg.get("max_videos_per_run", 5))
    dl_dir = os.path.join(TEMP_DIR, "downloads")
    os.makedirs(dl_dir, exist_ok=True)

    stats = {"found": len(items), "processed": 0, "success": 0, "skipped": 0, "failed": 0}

    for item in items:
        if stats["success"] >= max_per_run:
            print(f"🏁 [VNE-GO] Đã đạt giới hạn {max_per_run} video/lượt → dừng lượt này.")
            break

        vid = str(item.get("vid") or "")
        aid = str(item.get("aid") or "")
        title = str(item.get("title") or "").strip()
        desc = str(item.get("description") or "").strip()
        url = str(item.get("url") or "").strip()
        category = str(item.get("category") or "").strip()
        src_label = str(item.get("source_label") or "VNE-GO")

        print(f"\n🎬 [{src_label}] Xem xét: [{category}] ({item.get('time_post')}, {item.get('duration')}s) — {title}")

        # Lớp 1: Lịch sử Video Nhà Báo
        if is_vnego_seen(vid, aid, url):
            print("   ⏭️ Đã xử lý trong lịch sử → bỏ qua.")
            stats["skipped"] += 1
            continue

        # Lớp 2: Chống trùng bài báo / story vector toàn hệ thống
        story_dup = check_duplicate_story(title=title, body=desc or title, url=url)
        if story_dup.is_duplicate:
            print(f"   ⏭️ [Chống trùng Tin] Trùng với bài đã làm: '{story_dup.matched_title[:70]}' → bỏ qua.")
            record_vnego_history({
                **item,
                "status": "duplicate_story",
                "routed_channel": "",
                "route_reason": f"Trùng tin: {story_dup.matched_title[:80]}",
            })
            stats["skipped"] += 1
            continue

        # Lớp 2.5 (P0 Phạm vi bắt buộc): Lọc tiêu đề & mô tả trước khi tải — chỉ tin đời sống trong nước
        pre_scope = evaluate_domestic_life_scope(
            title=title,
            description=desc,
            category=category,
            url=url,
            source_type="vnego",
            stage="pre_download",
        )
        if (not pre_scope.passed) and (
            pre_scope.decision == "REJECT"
            or pre_scope.primary_category != "insufficient_evidence"
        ):
            print(f"   ⛔ [P0 Phạm vi đời sống - Pre-Download] {pre_scope.decision}: {pre_scope.reason}")
            record_vnego_history({
                **item,
                "status": "scope_review" if pre_scope.decision == "REVIEW" else "scope_rejected",
                "routed_channel": "",
                "route_reason": pre_scope.reason,
                "scope_decision": pre_scope.to_dict(),
            })
            stats["skipped"] += 1
            continue

        # Lớp 3: Tải MP4 HD từ HLS .m3u8
        dl = download_vnego_video(item, dl_dir)
        if not dl:
            print("   ❌ Tải video VNE-GO thất bại → bỏ qua.")
            stats["failed"] += 1
            continue

        try:
            # Lớp 4: Chống trùng Video Vector (Facebook/TikTok)
            vid_dup, _ = check_duplicate_video_vector(dl["path"], video_url=url, channel_id="vnego")
            if vid_dup.is_duplicate:
                print(f"   ⏭️ [Chống trùng Video Vector] {vid_dup.reason} ({vid_dup.matched_url}) → bỏ qua.")
                record_vnego_history({
                    **item,
                    "status": "duplicate_video",
                    "routed_channel": "",
                    "route_reason": f"Trùng video: {vid_dup.matched_url}",
                })
                stats["skipped"] += 1
                continue

            # Bước 5: Bóc tách thoại Whisper để đọc hiểu sâu nội dung trước khi xếp kênh
            print("   🎙️ Bóc tách lời thoại Whisper để phân tích nội dung & chọn kênh...")
            transcript = extract_transcript_from_media(dl["path"], model_name="base", language="vi") or ""

            # Bước 5.5 (P0 Phạm vi bắt buộc): Kiểm tra lại toàn văn + lời thoại + OCR trước khi dựng
            post_scope = evaluate_domestic_life_scope(
                title=title,
                description=desc,
                transcript=transcript,
                ocr_text=str(item.get("ocr_text") or ""),
                category=category,
                url=url,
                source_type="vnego",
                stage="pre_render",
            )
            if not post_scope.passed:
                print(f"   ⛔ [P0 Phạm vi đời sống - Pre-Render] {post_scope.decision}: {post_scope.reason}")
                record_vnego_history({
                    **item,
                    "status": "scope_review" if post_scope.decision == "REVIEW" else "scope_rejected",
                    "routed_channel": "",
                    "route_reason": post_scope.reason,
                    "scope_decision": post_scope.to_dict(),
                })
                stats["skipped"] += 1
                continue

            # Bước 6: Phân loại & xếp kênh tự động
            route = route_vnego_video(
                title=title,
                category=category,
                transcript=transcript,
                description=desc,
                enabled_channels=cfg.get("enabled_channels"),
                use_ai=bool(cfg.get("use_ai_router", True)),
            )
            if route.get("should_skip") or not route.get("channel_id"):
                print(f"   ⏭️ [Phân kênh] Bỏ qua bài này: {route.get('reason')}")
                record_vnego_history({
                    **item,
                    "status": "skipped",
                    "routed_channel": "",
                    "route_reason": route.get("reason", ""),
                })
                stats["skipped"] += 1
                continue

            target_channel = route["channel_id"]
            print(
                f"   🧭 [Phân kênh → {target_channel}] "
                f"(conf={route.get('confidence')}, method={route.get('method')}): {route.get('reason')}"
            )

            # Bước 7: Dựng video & đẩy Google Drive + Google Sheet bằng lõi chung FacebookPipeline
            source_dict = _resolve_channel_source_dict(target_channel, item, cfg.get("edit_mode", "auto"))
            video_payload = {
                "video_id": item["video_id"],
                "url": url,
                "caption": title,
                "pre_downloaded": dl,
                "pre_transcript": transcript,
                "source_platform": "vnego",
                "_caller_owns_download": True,
            }
            captured_result: dict[str, Any] = {}

            def _on_success(drive_link: str, final_path: str, sheet_row: Any) -> None:
                captured_result["drive_link"] = drive_link
                captured_result["final_path"] = final_path
                captured_result["sheet_row"] = sheet_row

            stats["processed"] += 1
            res = fb_engine._process_one_video(
                video=video_payload,
                source=source_dict,
                on_success=_on_success,
            )
            if res is True or res == "done":
                stats["success"] += 1
                record_vnego_history({
                    **item,
                    "status": "done",
                    "routed_channel": target_channel,
                    "route_confidence": route.get("confidence", 0.0),
                    "route_method": route.get("method", ""),
                    "route_reason": route.get("reason", ""),
                    "drive_link": captured_result.get("drive_link", ""),
                    "sheet_row": captured_result.get("sheet_row"),
                })
                print(
                    f"   ✅ [VNE-GO HOÀN TẤT → {target_channel}] "
                    f"Sheet #{captured_result.get('sheet_row')} | {captured_result.get('drive_link')}"
                )
            elif res in ("duplicate", "skip"):
                stats["skipped"] += 1
                record_vnego_history({
                    **item,
                    "status": str(res),
                    "routed_channel": target_channel,
                    "route_reason": route.get("reason", ""),
                })
            else:
                stats["failed"] += 1
                record_vnego_history({
                    **item,
                    "status": "failed",
                    "routed_channel": target_channel,
                    "route_reason": f"Render/AI không hoàn tất ({res})",
                })
        finally:
            if dl.get("path") and os.path.exists(dl["path"]):
                try:
                    os.remove(dl["path"])
                except OSError as cleanup_error:
                    print(f"   ⚠️ [VNE-GO] Không xóa được video nguồn tạm: {cleanup_error}")

    print(
        f"\n🏁 [VNE-GO] KẾT THÚC LƯỢT: tìm={stats['found']} | thành công={stats['success']} "
        f"| bỏ qua={stats['skipped']} | lỗi={stats['failed']}"
    )
    return stats


def main() -> None:
    parser = argparse.ArgumentParser(description="VnExpress VNE-GO Pipeline")
    parser.add_argument("--once", action="store_true", help="Chạy 1 lượt rồi dừng")
    parser.add_argument("--loop", action="store_true", help="Chạy lặp lại theo interval_minutes")
    parser.add_argument("--preview", action="store_true", help="Quét thử và in danh sách phân kênh JSON")
    args = parser.parse_args()

    if args.preview:
        rows = preview_vnego_candidates()
        print(json.dumps(rows, ensure_ascii=False, indent=2))
        return

    if args.loop:
        while True:
            cfg = load_vnego_config()
            try:
                run_vnego_once(cfg)
            except Exception as err:
                print(f"❌ [VNE-GO] Lỗi vòng chạy: {err}")
            wait_min = int(cfg.get("interval_minutes", 45))
            print(f"💤 [VNE-GO] Chờ {wait_min} phút trước lượt quét tiếp theo...")
            time.sleep(wait_min * 60)
    else:
        run_vnego_once()


if __name__ == "__main__":
    main()
