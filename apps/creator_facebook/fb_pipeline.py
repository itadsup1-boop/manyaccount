#!/usr/bin/env python3
"""Facebook News Auto Remix — Thin CLI entrypoint & stage orchestrator.

Stage implementations live in ``apps/creator_facebook/facebook_pipeline/``:
- ``config.py``: env, asset/media helpers, logo detection, text layout & voice config
- ``crawler.py`` / ``page_crawler.py`` / ``group_crawler.py``: Playwright crawling
- ``script_stage.py``: download, dedup, Whisper, AI analysis, hook fallback & quality gates
- ``render_stage.py`` / ``render_with_frame.py`` / ``render_no_frame.py``: TTS, FFmpeg & VideoQA
- ``publish_stage.py``: Group Review staging, Drive upload, Sheet persistence, vectors & cleanup
"""

from __future__ import annotations

import os
import shutil
import sys
import time
import uuid

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)
APP_DIR = os.path.dirname(os.path.abspath(__file__))
if APP_DIR not in sys.path:
    sys.path.insert(0, APP_DIR)

from facebook_pipeline.config import (  # noqa: E402
    FACEBOOK_DEFAULT_TARGET_CHANNEL,
    FACEBOOK_KARAOKE_SUBTITLES_ENABLED,
    FFMPEG_BINARY,
    FRAME_PATH,
    GDRIVE_FOLDER_ID,
    LOGO_PATH,
    QUALITY_LOG_PATH,
    TEMP_DIR,
    VOICE_PROFILE_ID,
    append_fb_quality_log as _append_quality_log,
    build_logo_blur_chain as _build_logo_blur_chain,
    detect_source_logo_regions as _detect_source_logo_regions,
    download_asset_safe as _download_asset_safe,
    get_media_duration as _get_duration,
    get_source_target_channel as _get_source_target_channel,
    is_horizontal_video as _is_horizontal,
    load_channel_text_config,
    read_env as _env,
    resolve_channel_edit_mode,
    resolve_text_settings,
    resolve_title_layout_box,
)
from facebook_pipeline.publish_stage import publish_or_stage_fb_video  # noqa: E402
from facebook_pipeline.render_no_frame import edit_video_no_frame  # noqa: E402
from facebook_pipeline.render_stage import (  # noqa: E402
    dispatch_fb_render_and_qa,
    synthesize_fb_voices,
)
from facebook_pipeline.render_with_frame import (  # noqa: E402
    edit_video_frame_only,
    edit_video_with_frame,
)
from facebook_pipeline.script_stage import (  # noqa: E402
    analyze_and_validate_fb_script,
    download_dedup_and_transcribe_fb,
)
from facebook_pipeline.source_config import EDIT_MODE_KEEP_ALL  # noqa: E402
from facebook_pipeline.source_repository import (  # noqa: E402
    claim_video_record,
    file_hash_exists,
    finalize_video_record,
    insert_video_record,
    load_active_sources,
    load_recent_video_ids,
    normalize_source_scope,
    update_scan_checkpoint,
    video_id_exists,
)
from fb_crawler import crawl_facebook_videos  # noqa: E402
from shared.core.pipeline_state import PipelineLifecycle  # noqa: E402
from shared.core.prompt_builder import get_content_profile  # noqa: E402
from shared.core.rights_guard import guard_source_rights  # noqa: E402
from shared.core.source_ranker import rank_candidates, should_process_candidate  # noqa: E402
from shared.services.supabase_api import supabase  # noqa: E402


class FBNewsPipeline:
    def __init__(self, source_scope="page", channels: list[str] | None = None):
        os.makedirs(TEMP_DIR, exist_ok=True)
        self.source_scope = normalize_source_scope(source_scope)
        self.channels = [str(c).strip() for c in (channels or []) if str(c or "").strip()]
        self.stats = {"scanned": 0, "new": 0, "completed": 0, "failed": 0}

    def run(self):
        self.stats = {"scanned": 0, "new": 0, "completed": 0, "failed": 0}
        print("═" * 55)
        scope_label = {"page": "PAGE", "group": "GROUP", "all": "PAGE + GROUP"}[self.source_scope]
        print(f"  🚀 BẮT ĐẦU PIPELINE FACEBOOK {scope_label}")
        if self.channels:
            print(f"  🎯 Kênh được chọn cào: {', '.join(self.channels)}")
        else:
            print("  🌐 Kênh được chọn cào: Tất cả các kênh")
        print("═" * 55)

        sources = self._get_active_sources()
        print(f"📋 {len(sources)} nguồn Facebook active phù hợp kênh đã chọn")
        if not sources:
            if self.channels:
                print(f"💤 Các kênh [{', '.join(self.channels)}] chưa có nguồn {scope_label} nào đang bật.")
            else:
                print("💤 Chưa có nguồn nào. Thêm trên giao diện.")
            return

        for source in sources:
            try:
                self._process_source(source)
            except Exception as exc:
                print(f"🔥 Lỗi nguồn {source.get('source_name')}: {exc}")

        print()
        print("═" * 55)
        s = self.stats
        print(f"📊 KẾT QUẢ: {s['scanned']} nguồn | {s['new']} mới | {s['completed']} xong | {s['failed']} lỗi")
        print("═" * 55)

    def _process_source(self, source: dict):
        name = source.get("source_name", "")
        url = source.get("source_url", "")
        last_vid = source.get("last_video_id")
        source_type = source["source_type"]
        edit_mode = source["edit_mode"]
        max_videos = source["max_videos_per_scan"]
        max_age_hours = int(source.get("max_video_age_hours") or 0)

        print(f"\n📡 ── {name} ──")
        print(f"   URL: {url}")
        print(f"   Loại: {source_type} | Mode: {edit_mode} | Tối đa: {max_videos} bài")
        print(f"   Last video: {last_vid or '(chưa có)'}")
        self.stats["scanned"] += 1

        target_channel_for_via = _get_source_target_channel(source)
        known_video_ids = load_recent_video_ids(supabase, source)
        if known_video_ids:
            print(f"   🧭 Đã nạp {len(known_video_ids)} mã bài cũ từ lịch sử để chặn quét trùng.")
        all_videos = crawl_facebook_videos(
            url,
            max_videos=max_videos,
            source_type=source_type,
            max_age_hours=max_age_hours,
            channel_id=target_channel_for_via,
            last_video_id=last_vid,
            known_video_ids=known_video_ids,
        )
        if not all_videos:
            print("   💤 Không có video mới nào (hoặc đã chạm mốc bài cũ).")
            self._update_scan_time(source)
            return

        new_videos = []
        for idx, v in enumerate(all_videos):
            vid = str(v.get("video_id") or "").strip()
            pid = str(v.get("post_id") or "").strip()
            if last_vid and (vid == last_vid or pid == last_vid):
                if idx == 0 and len(all_videos) > 1:
                    print(f"   📌 Bỏ qua bài đầu tiên trùng last_video_id [{last_vid}] (có thể là bài ghim)")
                    continue
                print(f"   📌 Gặp mốc bài lần trước [{last_vid}] → dừng lấy các bài cũ phía sau")
                break
            if (vid and vid in known_video_ids) or (pid and pid in known_video_ids):
                print(f"   ⏭️ Bỏ qua bài cũ đã từng lấy [{vid or pid}]")
                continue
            new_videos.append(v)

        if not new_videos:
            print("   💤 Không có video mới.")
            self._update_scan_time(source)
            return

        print(f"   ✨ {len(new_videos)} video MỚI")
        self.stats["new"] += len(new_videos)

        target_tiktok_id = _get_source_target_channel(source)
        editorial_profile = get_content_profile(target_tiktok_id, source.get("extra_content", ""))
        ranked_videos = rank_candidates(new_videos, editorial_profile, source_type="facebook")
        handled_ids: set[str] = set()

        for idx, video in enumerate(ranked_videos, 1):
            source_rank = video.get("source_rank", {})
            print(f"\n   ▶️ Video {idx}/{len(ranked_videos)}: [{video['video_id']}]")
            print(f"      Caption: {video['caption'][:80]}...")
            print(
                f"      🧭 SourceRanker: {source_rank.get('total_score', 0)}/100 "
                f"({source_rank.get('status', 'unscored')})"
            )
            if not should_process_candidate(video):
                print(
                    "      ℹ️ SourceRanker chấm metadata thấp (caption ngắn/ít từ khóa) "
                    "→ vẫn giữ lại để xử lý video."
                )

            if self._check_video_id_exists(source, video["video_id"]):
                print("      ⏭️ Bài/video đã xử lý trước đó → bỏ qua.")
                handled_ids.add(video["video_id"])
                continue

            rights = guard_source_rights(video, source)
            if not rights.passed:
                print(f"      ⛔ RightsGuard chặn: {' '.join(rights.errors)}")
                handled_ids.add(video["video_id"])
                continue
            if rights.requires_review:
                print(f"      ⚠️ RightsGuard: {' '.join(rights.warnings)}")

            # P0 Mandatory Domestic Life Scope Gate (Pre-Download) — runs even if skip_topic_filter / single-channel / keep_all
            from shared.core.editorial.domestic_scope import evaluate_domestic_life_scope

            pre_scope = evaluate_domestic_life_scope(
                title=str(video.get("caption") or video.get("title") or ""),
                description=str(video.get("description") or ""),
                url=str(video.get("url") or ""),
                source_type=str(source.get("source_type") or "facebook"),
                stage="pre_download",
                is_community_source=(str(source.get("source_type") or "").strip().lower() == "group"),
                verified_story=bool(video.get("verified_story", False)),
            )
            if pre_scope.decision == "REJECT":
                print(f"      ⛔ [P0 Phạm vi đời sống - Pre-Download] {pre_scope.reason}")
                handled_ids.add(video["video_id"])
                continue

            record_id = None
            if not source.get("is_telegram_bot"):
                record_id = self._claim_video_record(source, video)
                if not record_id:
                    print("      ⏭️ Video vừa được tiến trình khác claim → bỏ qua.")
                    handled_ids.add(video["video_id"])
                    continue

            result = self._process_one_video(video, source, rights=rights, record_id=record_id)
            if result is True or result == "pending_review":
                self.stats["completed"] += 1
                handled_ids.add(video["video_id"])
            elif result in {"skip", "duplicate"}:
                handled_ids.add(video["video_id"])
            else:
                self.stats["failed"] += 1

        latest_done_id = next((v["video_id"] for v in new_videos if v["video_id"] in handled_ids), None)
        self._update_scan_time(source, latest_done_id)
        if latest_done_id:
            print(f"   ☁️ Đã lưu mốc bài mới nhất: last_video_id = {latest_done_id}")

    def _process_one_video(self, video: dict, source: dict, rights=None, on_success=None, on_error=None, record_id=None):
        if rights is None:
            rights = guard_source_rights(video, source)

        job_id = uuid.uuid4().hex[:8]
        work_dir = os.path.join(TEMP_DIR, f"job_{job_id}")
        os.makedirs(work_dir, exist_ok=True)
        lifecycle = PipelineLifecycle("facebook", video.get("url", ""))
        quality_score = 0
        qa_result = None
        downloaded_path = ""
        caller_owns_download = bool(video.get("_caller_owns_download"))

        try:
            is_external_source = str(source.get("source_type") or "").strip().lower() in ("vnego", "youtube")
            if record_id is None and not source.get("is_telegram_bot") and not is_external_source:
                record_id = self._claim_video_record(source, video)
                if not record_id:
                    print("      ⏭️ Video đã được claim/xử lý trước đó → bỏ qua.")
                    return "duplicate"

            edit_mode = source.get("edit_mode", "")
            resolved_mode_cfg = resolve_channel_edit_mode(source, _get_source_target_channel(source))
            dl_out = download_dedup_and_transcribe_fb(
                video,
                source,
                is_vnego_source=is_external_source,
                keep_all=(resolved_mode_cfg.get("base_mode") == EDIT_MODE_KEEP_ALL),
                check_hash_exists_fn=self._check_hash_exists,
            )
            if isinstance(dl_out.get("dl"), dict):
                downloaded_path = str(dl_out["dl"].get("path") or "")
            if dl_out["status"] != "ok":
                return dl_out["status"]

            script_out = analyze_and_validate_fb_script(
                lifecycle=lifecycle,
                video=video,
                source=source,
                dl=dl_out["dl"],
                caption=dl_out["caption"],
                whisper_transcript=dl_out["whisper_transcript"],
                rights=rights,
            )
            if script_out["status"] != "ok":
                return script_out["status"]

            quality_score = script_out["quality_score"]
            effective_mode_cfg = script_out.get("edit_mode_cfg") or resolved_mode_cfg
            hook_voice_path, script_voice_path, tone = synthesize_fb_voices(
                lifecycle=lifecycle,
                ai_result=script_out["ai_result"],
                hook=script_out["hook"],
                script_voice=script_out["script_voice"],
                target_tiktok_id=script_out["target_tiktok_id"],
                work_dir=work_dir,
                job_id=job_id,
                pass_through=script_out["pass_through"],
                have_frame=script_out["have_frame"],
                title_script=script_out["title_script"],
                intro_frame_clean_ai=script_out["intro_frame_clean_ai"],
                hook_then_original=script_out["hook_then_original"],
                title_only=script_out["title_only"],
                mode_cfg=effective_mode_cfg,
            )

            render_out = dispatch_fb_render_and_qa(
                lifecycle=lifecycle,
                dl=dl_out["dl"],
                video=video,
                source=source,
                ai_result=script_out["ai_result"],
                hook=script_out["hook"],
                script_voice=script_out["script_voice"],
                title=script_out["title"],
                tone=tone,
                hook_voice_path=hook_voice_path,
                script_voice_path=script_voice_path,
                work_dir=work_dir,
                job_id=job_id,
                target_tiktok_id=script_out["target_tiktok_id"],
                quality_score=quality_score,
                pass_through=script_out["pass_through"],
                title_script=script_out["title_script"],
                intro_frame_clean_ai=script_out["intro_frame_clean_ai"],
                have_frame=script_out["have_frame"],
                channel_force_frame=script_out["channel_force_frame"],
                detected_competitor_frame=script_out["detected_competitor_frame"],
                cv_frame_detected=script_out["cv_frame_detected"],
                hook_then_original=script_out["hook_then_original"],
                title_only=script_out["title_only"],
                edit_with_frame_fn=self._edit_video_with_frame,
                edit_no_frame_fn=self._edit_video_no_frame,
                mode_cfg=effective_mode_cfg,
            )
            qa_result = render_out["qa_result"]

            return publish_or_stage_fb_video(
                lifecycle=lifecycle,
                source=source,
                video=video,
                dl=dl_out["dl"],
                ai_result=script_out["ai_result"],
                final_path=render_out["final_path"],
                work_dir=work_dir,
                job_id=job_id,
                qa_result=qa_result,
                quality_score=quality_score,
                caption=dl_out["caption"],
                target_tiktok_id=script_out["target_tiktok_id"],
                computed_video_sig=dl_out["computed_video_sig"],
                hook_then_original=script_out["hook_then_original"],
                edit_mode=edit_mode,
                have_frame=script_out["have_frame"],
                detected_competitor_frame=script_out["detected_competitor_frame"],
                have_frame_ai=script_out.get("have_frame_ai"),
                have_frame_opencv=script_out.get("have_frame_opencv"),
                frame_intervals=script_out.get("frame_intervals"),
                record_id=record_id,
                finalize_video_record_fn=self._finalize_video_record,
                on_success=on_success,
            )
        except Exception as exc:
            failure = lifecycle.fail_from_exception(exc)
            _append_quality_log(
                "facebook",
                source.get("source_name", ""),
                quality_score,
                "failed",
                stage=failure.stage,
                item_id=video.get("url", ""),
                error_code=failure.error_code,
                retryable=failure.retryable,
                message=failure.message,
                qa=qa_result.to_dict() if qa_result else None,
            )
            print(f"      ❌ {failure.error_code} ({failure.stage}): {failure.message}")
            import traceback

            traceback.print_exc()
            if on_error:
                on_error(f"{failure.error_code} ({failure.stage}): {failure.message}")
            return False
        finally:
            # Mỗi job phải tự dọn render/voice tạm ở mọi đường thoát. Nguồn đã
            # tải sẵn (YouTube/VNE-GO) do pipeline gọi sở hữu để hỗ trợ broadcast.
            if os.path.isdir(work_dir):
                shutil.rmtree(work_dir, ignore_errors=True)
            runtime_download_path = str(video.pop("_runtime_download_path", "") or "")
            cleanup_download_path = downloaded_path or runtime_download_path
            if cleanup_download_path and not caller_owns_download and os.path.isfile(cleanup_download_path):
                try:
                    os.remove(cleanup_download_path)
                except OSError as cleanup_error:
                    print(f"      ⚠️ Không xóa được video nguồn tạm: {cleanup_error}")

    # ── Render Delegates (preserved for direct callers & tests) ──
    def _edit_video_with_frame(self, *args, **kwargs):
        return edit_video_with_frame(*args, **kwargs)

    def _edit_video_frame_only(self, *args, **kwargs):
        return edit_video_frame_only(*args, **kwargs)

    def _edit_video_no_frame(self, *args, **kwargs):
        return edit_video_no_frame(*args, **kwargs)

    # ── Supabase Repository Delegates ──
    def _get_active_sources(self) -> list:
        all_sources = load_active_sources(supabase, self.source_scope)
        if not self.channels:
            return all_sources
        allowed = {ch.lower() for ch in self.channels}
        return [src for src in all_sources if _get_source_target_channel(src).lower() in allowed]

    def _update_scan_time(self, source: dict, last_video_id: str | None = None):
        try:
            update_scan_checkpoint(supabase, source, last_video_id)
        except Exception as error:
            print(f"      ⚠️ Không cập nhật được checkpoint: {error}")

    def _insert_video_record(self, source: dict, video: dict, dl: dict, ai_result: dict, final_path: str) -> str | None:
        try:
            return insert_video_record(supabase, source, video, dl, ai_result, final_path)
        except Exception as exc:
            if "23505" in str(exc):
                return None
            print(f"      ⚠️ DB insert lỗi: {exc}")
            return None

    def _claim_video_record(self, source: dict, video: dict) -> str | None:
        return claim_video_record(supabase, source, video)

    def _finalize_video_record(self, source: dict, record_id: str, dl: dict, ai_result: dict, final_path: str, *, drive_link: str | None = None, sheet_row: int | None = None) -> None:
        finalize_video_record(supabase, source, record_id, dl, ai_result, final_path, drive_link=drive_link, sheet_row=sheet_row)

    def _check_hash_exists(self, file_hash: str, source: dict) -> bool:
        try:
            return file_hash_exists(supabase, source, file_hash)
        except Exception as error:
            print(f"      ❌ Không xác minh được hash với Supabase: {error}")
            raise RuntimeError("Không thể kiểm tra video trùng; đã dừng để tránh tạo bản sao.") from error

    def _check_video_id_exists(self, source: dict, video_id: str) -> bool:
        try:
            return video_id_exists(supabase, source, video_id)
        except Exception as error:
            print(f"      ❌ Không xác minh được Facebook video ID với Supabase: {error}")
            raise RuntimeError("Không thể kiểm tra video trùng; đã dừng để tránh tạo bản sao.") from error


def main():
    import argparse

    parser = argparse.ArgumentParser(description="Facebook News Auto Remix Pipeline")
    parser.add_argument(
        "command",
        nargs="?",
        default="run-once",
        choices=["run-once", "start", "login"],
        help="run-once: chạy 1 lần | start: chạy liên tục | login: login Facebook",
    )
    parser.add_argument("--interval", type=int, default=30, help="Khoảng cách giữa các lần quét (phút)")
    parser.add_argument(
        "--source-scope",
        choices=["page", "group", "all"],
        default="page",
        help="page: chỉ nguồn Page cũ | group: chỉ nguồn Group | all: cả hai",
    )
    parser.add_argument(
        "--channels",
        type=str,
        default="",
        help="Danh sách kênh cần cào, phân cách bằng dấu phẩy (VD: Adsupnews,gbn.car.24h)",
    )
    args = parser.parse_args()

    if args.command == "login":
        from fb_crawler import login_facebook_interactive

        login_facebook_interactive()
        return

    selected_channels = [ch.strip() for ch in str(args.channels or "").split(",") if ch.strip()]
    pipeline = FBNewsPipeline(source_scope=args.source_scope, channels=selected_channels)

    if args.command == "run-once":
        pipeline.run()
    elif args.command == "start":
        print(f"⏱️ Chạy liên tục, quét mỗi {args.interval} phút")
        while True:
            pipeline.run()
            print(f"\n📅 Đợi {args.interval} phút...\n")
            time.sleep(args.interval * 60)


if __name__ == "__main__":
    main()
