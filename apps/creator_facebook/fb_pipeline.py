#!/usr/bin/env python3
"""
═══════════════════════════════════════════════════════
  Facebook News Auto Remix — Pipeline chính

  FLOW:
  1. Cào 10 video (reels) từ Facebook page
  2. Lọc video mới (so sánh last_video_id)
  3. Với mỗi video mới:
     a. Download video
     b. Gửi video + caption cho ChatGPT → nhận JSON
     c. Ghi JSON lên Google Sheet (hook→B+E, script_voice→C, title→I)
     d. Tạo voice hook (cột E)
     e. Nếu CÓ FRAME → tạo thêm voice script (cột C) → edit giống TikTok
        Nếu KHÔNG FRAME → hook intro (mute+voice) + body (audio gốc) + logo xuyên suốt
     f. Cập nhật last_video_id
═══════════════════════════════════════════════════════
"""

import os
import sys
import time
import json
import shutil
import uuid
import subprocess
from datetime import datetime, timezone

# Thêm project chính vào path
# apps/creator_facebook/fb_pipeline.py → apps/creator_facebook → apps → mannyAccount (project root)
PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, PROJECT_ROOT)

# Import từ project chính
from shared.services.supabase_api import SupabaseAPI, supabase
from shared.services.tts_api import create_voice_full_pipeline, probe_audio_duration
from shared.core.channel_editorial import (
    TARGET_VIDEO_DURATION_SECONDS,
    TARGET_VOICE_SPEED,
    get_channel_voice_speed,
)
from shared.core.content_repair import (
    prepare_content_with_single_repair,
    summarize_validation,
)
from shared.core.prompt_builder import get_content_profile
from shared.core.evidence_guard import (
    EVIDENCE_GUARD_ENABLED,
    guard_evidence,
    summarize_evidence,
)
from shared.core.rights_guard import guard_source_rights
from shared.core.visual_grounding import guard_visual_grounding, summarize_visual_grounding
from shared.core.social_evidence import build_social_evidence_pack
from shared.core.social_quality_gate import evaluate_social_quality, summarize_social_quality
from shared.core.source_ranker import rank_candidates, should_process_candidate
from shared.core.story_dedup import check_duplicate_story, record_processed_story
from shared.core.video_vector_dedup import (
    check_duplicate_video_vector,
    record_processed_video_vector,
)
from shared.core.pipeline_state import PipelineLifecycle, PipelineStageError
from shared.core.quality_log import append_quality_event
from shared.core.video_qa import run_video_qa
from shared.core.safe_zone import plan_text_layout
from shared.core.beat_timeline import plan_beat_timeline, resolve_intro_overlay_text
from shared.core.video_encoding import (
    CLEAN_METADATA_ARGS,
    build_color_filter,
    final_output_args,
    resolve_color_grade,
)
from shared.services.music_selector import build_ducked_mix_filter, select_music
from shared.services.audio_director import plan_audio_cues
from shared.core.ffmpeg_utils import ffprobe_command, resolve_ffmpeg_binary
from shared.modules.subtitle_renderer import (
    generate_text_ass,
    generate_word_ass,
    get_subtitle_preset,
)
from shared.modules.whisper_transcriber import extract_transcript_from_media

# Import từ fb-news-pipeline
from fb_crawler import crawl_facebook_videos
from fb_downloader import download_video
from facebook_pipeline.hook_mode import (
    build_low_data_hook_fallback,
    clean_facebook_caption,
    filter_qa_blocking_errors,
    is_low_data_reason,
    prepare_hook_content,
)
from facebook_pipeline.title_mode import prepare_title_only_content
from facebook_pipeline.group_review import stage_group_review
from facebook_pipeline.source_repository import (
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
from facebook_pipeline.source_config import (
    EDIT_MODE_HOOK_THEN_ORIGINAL,
    EDIT_MODE_KEEP_ALL,
    EDIT_MODE_TITLE_ONLY,
    EDIT_MODE_TITLE_SCRIPT,
    SOURCE_TYPE_GROUP,
)

FFMPEG_BINARY = resolve_ffmpeg_binary()
from shared.modules.video_remix import (
    conform_video_passthrough,
    create_video_title_script_mode,
)
from shared.core.ai_provider_factory import analyze_video_content, get_configured_ai_provider
from fb_sheet_api import save_fb_to_sheet, update_fb_finished_time, update_fb_drive_link, update_fb_status, update_fb_status_m

TEMP_DIR = os.path.join(os.path.dirname(__file__), "temp")
APP_DIR = os.path.dirname(os.path.abspath(__file__))

# Đọc config từ .env
def _env(key, default=""):
    env_path = os.path.join(PROJECT_ROOT, ".env")
    if os.path.exists(env_path):
        # Bắt buộc UTF-8: mặc định của Windows là cp1252 nên chỉ cần .env có
        # một ký tự tiếng Việt (kể cả trong dòng ghi chú) là toàn bộ pipeline
        # crash ngay khi import.
        with open(env_path, "r", encoding="utf-8", errors="replace") as f:
            for line in f:
                line = line.strip()
                if line.startswith(key + "="):
                    return line.split("=", 1)[1].strip()
    return default

# ID cu "cb6f4c6a-..." khong con ton tai tren server voice.adsup.vn (API tra
# 400 "not found") - da xac minh va doi sang ID con hoat dong that.
VOICE_PROFILE_ID = _env("VOICEBOX_PROFILE_ID", "3fb3db24-b0af-4db4-b75f-b897f0431843")
GDRIVE_FOLDER_ID = _env("DRIVE_FOLDER_ID", _env("GDRIVE_FOLDER_ID", "1VgkkbUJ82kxzWXJH8cfn7UFMMFBKQkzS"))

# Logo/frame paths
LOGO_PATH = os.path.join(PROJECT_ROOT, "assets", "logo.png")
FRAME_PATH = os.path.join(PROJECT_ROOT, "assets", "frame.png")
FACEBOOK_DEFAULT_TARGET_CHANNEL = "Adsupnews"
# Social source videos keep their original visual treatment. Karaoke captions
# are reserved for the article pipeline, which uses article_ffmpeg.py.
FACEBOOK_KARAOKE_SUBTITLES_ENABLED = False


QUALITY_LOG_PATH = os.path.join(PROJECT_ROOT, "data", "quality_log.jsonl")


def _detect_source_logo_regions(source_video: str, source: dict | None = None) -> list[tuple[int, int, int, int]]:
    """Phát hiện vùng logo góc trên-phải rộng ngang (≤44% ngang × 25% dọc = x:604..1080, y:0..480).

    Với nguồn VNE-GO, mở rộng đủ bề ngang (x=604..1080) để che trọn cả logo `VnE GO`
    và dòng `Nguồn: ...` nằm ngay bên dưới mà không chạm sang phụ đề bên trái.
    """
    is_vnego = (
        str((source or {}).get("source_type") or "").strip().lower() == "vnego"
        and str((source or {}).get("source_portal") or "vnego").strip().lower() == "vnego"
    )
    regions: list[tuple[int, int, int, int]] = []
    try:
        from shared.modules.logo_detector import detect_logo_regions

        regions = detect_logo_regions(
            source_video,
            corner_frac_w=0.44,
            corner_frac_h=0.25,
            allowed_corners=("top_right",),
        )
    except Exception as _le:
        print(f"   ⚠️ Logo detection lỗi: {_le}")

    if is_vnego:
        if regions:
            x, y, w, h = regions[0]
            nx = min(x, 604)
            nx1 = 1080
            ny = max(0, min(y, 200))
            ny1 = min(480, max(y + h, ny + 210))
            regions = [(nx, ny, nx1 - nx, ny1 - ny)]
        else:
            regions = [(604, 180, 476, 240)]

    if regions:
        print(f"   🔍 Phát hiện {len(regions)} vùng logo góc trên-phải (≤44% ngang × 25% dọc) → blur {regions}")
    return regions


def _build_logo_blur_chain(pre_label: str, regions: list) -> list:
    """
    Generate filter_complex lines to blur detected logo regions.
    Input label: pre_label.  Output label: always [bg] (ready to use as current).
    Each region is (x, y, w, h) in 1080x1920 space.
    """
    parts = []
    prev = pre_label
    for i, (x, y, w, h) in enumerate(regions):
        out = "[bg]" if i == len(regions) - 1 else f"[lb{i}]"
        parts.append(f"{prev}split=2[lbbg{i}][lbfg{i}]")
        parts.append(f"[lbfg{i}]crop={w}:{h}:{x}:{y},avgblur=15[lbb{i}]")
        parts.append(f"[lbbg{i}][lbb{i}]overlay={x}:{y}{out}")
        prev = out
    return parts


def _append_quality_log(
    pipeline: str,
    source_name: str,
    quality_score: int,
    status: str,
    reason: str = "",
    **metadata,
):
    """Ghi 1 dòng JSON vào quality_log.jsonl để Telegram bot đọc báo cáo."""
    try:
        append_quality_event(
            pipeline,
            source_name,
            quality_score,
            status,
            reason,
            log_path=QUALITY_LOG_PATH,
            **metadata,
        )
    except Exception:
        pass


def _get_source_target_channel(source: dict) -> str:
    value = str(source.get("id_tiktok") or "").strip()
    return value or FACEBOOK_DEFAULT_TARGET_CHANNEL


def load_channel_text_config(channel_id: str) -> dict:
    """Đọc cấu hình chữ của kênh tại assets/channels/<kênh>/config.json.

    Bảng ``facebook_sources`` không có cột text_x/text_y1/text_size…, nên nếu
    chỉ đọc từ record nguồn thì mọi thiết lập vị trí chữ mà operator đặt trên
    Web Hub đều bị bỏ qua và video luôn dùng giá trị mặc định.
    """
    clean_id = str(channel_id or "").strip()
    if not clean_id:
        return {}
    config_path = os.path.join(
        PROJECT_ROOT, "assets", "channels", clean_id, "config.json"
    )
    try:
        with open(config_path, "r", encoding="utf-8") as config_file:
            data = json.load(config_file)
        return data if isinstance(data, dict) else {}
    except (OSError, json.JSONDecodeError):
        return {}


def resolve_text_settings(source: dict, channel_id: str) -> dict:
    """Gộp cấu hình chữ: cấu hình kênh làm nền, record nguồn ghi đè nếu có."""
    merged = dict(load_channel_text_config(channel_id))
    for key, value in (source or {}).items():
        if key.startswith("text_") and value not in (None, ""):
            merged[key] = value
    return merged


def resolve_title_layout_box(text_cfg: dict) -> tuple[int, int]:
    """Return (max width, absolute left X) used by the Facebook title renderer.

    Unified with Bài Báo & TikTok:
    - ``text_w`` is a fraction (0.25–0.98) of the 1080px canvas.
    - ``text_x`` is the horizontal offset from center (0 = centered).
    """
    try:
        width_ratio = float(text_cfg.get("text_w", 0.75))
    except (TypeError, ValueError):
        width_ratio = 0.75
    width_ratio = max(0.25, min(0.98, width_ratio))
    max_width = max(270, min(1060, int(round(1080 * width_ratio))))
    try:
        x_offset = int(round(float(text_cfg.get("text_x", 0) or 0)))
    except (TypeError, ValueError):
        x_offset = 0
    centered_left = int(round((1080 - max_width) / 2))
    abs_x = max(0, min(1080 - max_width, centered_left + x_offset))
    return max_width, abs_x


def _download_asset_safe(folder: str, filename: str) -> str | None:
    """Tải asset (frame/font/logo) từ Supabase Storage về assets/ nếu chưa có."""
    if not filename or filename == "-- Trống --":
        return None
    if os.path.isabs(filename):
        return filename if os.path.exists(filename) else None
    local_dir = os.path.join(PROJECT_ROOT, "assets", folder)
    os.makedirs(local_dir, exist_ok=True)
    local_path = os.path.join(local_dir, filename)
    if not os.path.exists(local_path):
        print(f"      📥 Đang tải {filename} từ Supabase Storage...")
        from shared.services.supabase_api import SupabaseAPI
        SupabaseAPI.download_asset("assets", folder, local_dir, filename)
    return local_path if os.path.exists(local_path) else None


def _get_duration(file_path: str) -> float:
    """Lấy duration file media bằng ffprobe"""
    try:
        result = subprocess.run(
            ffprobe_command("-v", "quiet", "-show_entries", "format=duration",
                            "-of", "csv=p=0", file_path),
            capture_output=True, text=True, timeout=10
        )
        return float(result.stdout.strip())
    except:
        return 0.0

def _is_horizontal(file_path: str) -> bool:
    """Kiểm tra xem video có phải là video ngang không (width > height)"""
    try:
        result = subprocess.run(
            ffprobe_command("-v", "quiet", "-select_streams", "v:0",
                            "-show_entries", "stream=width,height", "-of", "csv=s=x:p=0", file_path),
            capture_output=True, text=True, timeout=10
        )
        w, h = map(int, result.stdout.strip().split('x'))
        return w > h
    except:
        return False


class FBNewsPipeline:
    def __init__(self, source_scope="page", channels: list[str] | None = None):
        os.makedirs(TEMP_DIR, exist_ok=True)
        self.source_scope = normalize_source_scope(source_scope)
        self.channels = [
            str(c).strip()
            for c in (channels or [])
            if str(c or "").strip()
        ]
        self.stats = {"scanned": 0, "new": 0, "completed": 0, "failed": 0}

    # ═══════════════════════════════════════════════════
    #  CHẠY PIPELINE 1 LẦN
    # ═══════════════════════════════════════════════════
    def run(self):
        self.stats = {"scanned": 0, "new": 0, "completed": 0, "failed": 0}

        print("═" * 55)
        scope_label = {
            "page": "PAGE",
            "group": "GROUP",
            "all": "PAGE + GROUP",
        }[self.source_scope]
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
            except Exception as e:
                print(f"🔥 Lỗi nguồn {source.get('source_name')}: {e}")

        print()
        print("═" * 55)
        s = self.stats
        print(f"📊 KẾT QUẢ: {s['scanned']} nguồn | {s['new']} mới | {s['completed']} xong | {s['failed']} lỗi")
        print("═" * 55)

    # ═══════════════════════════════════════════════════
    #  XỬ LÝ 1 NGUỒN
    # ═══════════════════════════════════════════════════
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
        print(
            f"   Loại: {source_type} | Mode: {edit_mode} | "
            f"Tối đa: {max_videos} bài"
        )
        print(f"   Last video: {last_vid or '(chưa có)'}")
        self.stats["scanned"] += 1

        # BƯỚC 1: Tải trước danh sách bài đã lấy của nguồn này để dừng cuộn ngay khi chạm mốc bài cũ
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

        # BƯỚC 2: Lọc video mới (chống bài ghim & dừng ngay khi chạm mốc bài cũ)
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

        # BƯỚC 3: Xếp hạng rẻ bằng metadata rồi mới download/gọi AI.
        target_tiktok_id = _get_source_target_channel(source)
        editorial_profile = get_content_profile(
            target_tiktok_id,
            source.get("extra_content", ""),
        )
        ranked_videos = rank_candidates(
            new_videos,
            editorial_profile,
            source_type="facebook",
        )
        handled_ids = set()

        for i, video in enumerate(ranked_videos, 1):
            source_rank = video.get("source_rank", {})
            print(f"\n   ▶️ Video {i}/{len(ranked_videos)}: [{video['video_id']}]")
            print(f"      Caption: {video['caption'][:80]}...")
            print(
                f"      🧭 SourceRanker: {source_rank.get('total_score', 0)}/100 "
                f"({source_rank.get('status', 'unscored')})"
            )

            if not should_process_candidate(video):
                # Nguồn Page/Group đã do operator chủ động chọn theo từng kênh;
                # nhiều bài đời sống/giao thông có caption ngắn ("Các cháu đi đường thế này...")
                # nên chỉ dùng SourceRanker để sắp xếp ưu tiên, không loại oan trước khi xem video.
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

            # Claim sau các kiểm tra rẻ, trước download/render/upload để hai
            # lượt chạy không thể cùng tạo ra hai file cho một video.
            record_id = None
            if not source.get("is_telegram_bot"):
                record_id = self._claim_video_record(source, video)
                if not record_id:
                    print("      ⏭️ Video vừa được tiến trình khác claim → bỏ qua.")
                    handled_ids.add(video["video_id"])
                    continue

            result = self._process_one_video(
                video, source, rights=rights, record_id=record_id
            )

            if result is True or result == "pending_review":
                self.stats["completed"] += 1
                handled_ids.add(video["video_id"])
            elif result in {"skip", "duplicate"}:
                handled_ids.add(video["video_id"])
            else:
                self.stats["failed"] += 1

        # BƯỚC 4: Cập nhật last_video_id lên bài mới nhất đã xử lý để lần sau không quét lại bài cũ
        latest_done_id = next(
            (v["video_id"] for v in new_videos if v["video_id"] in handled_ids),
            None,
        )
        self._update_scan_time(source, latest_done_id)
        if latest_done_id:
            print(f"   ☁️ Đã lưu mốc bài mới nhất: last_video_id = {latest_done_id}")

    # ═══════════════════════════════════════════════════
    #  XỬ LÝ 1 VIDEO
    # ═══════════════════════════════════════════════════
    def _process_one_video(self, video: dict, source: dict, rights=None, on_success=None, on_error=None, record_id=None) -> bool:
        if rights is None:
            rights = guard_source_rights(video, source)

        job_id = uuid.uuid4().hex[:8]
        work_dir = os.path.join(TEMP_DIR, f"job_{job_id}")
        os.makedirs(work_dir, exist_ok=True)
        lifecycle = PipelineLifecycle("facebook", video.get("url", ""))
        quality_score = 0
        qa_result = None

        try:
            is_vnego_source = str(source.get("source_type") or "").strip().lower() == "vnego"
            if record_id is None and not source.get("is_telegram_bot") and not is_vnego_source:
                record_id = self._claim_video_record(source, video)
                if not record_id:
                    print("      ⏭️ Video đã được claim/xử lý trước đó → bỏ qua.")
                    return "duplicate"

            caption = video.get("caption", "").strip()
            edit_mode = source.get("edit_mode", "")
            hook_then_original = edit_mode == EDIT_MODE_HOOK_THEN_ORIGINAL
            keep_all = edit_mode == EDIT_MODE_KEEP_ALL
            title_only = edit_mode == EDIT_MODE_TITLE_ONLY
            title_script = edit_mode == EDIT_MODE_TITLE_SCRIPT
            intro_frame_clean_ai = edit_mode == "intro_frame_body_clean_ai_voice"
            # Pass-through: giữ nguyên bytes video gốc, không AI/TTS/dựng lại.
            # Mode 3 (chỉ tiêu đề) KHÔNG pass-through: intro mới (voice tiêu đề
            # + frame kênh) ghép trước thân video gốc giữ nguyên tiếng.
            pass_through = keep_all

            # ── [1/6] Download video ──
            if isinstance(video.get("pre_downloaded"), dict) and video["pre_downloaded"].get("path"):
                dl = video["pre_downloaded"]
                print(f"      📥 [1/6] Dùng video đã tải sẵn ({os.path.basename(dl['path'])})")
            else:
                print(f"      📥 [1/6] Download...")
                dl = download_video(
                    video["url"],
                    video["video_id"],
                    source_type=source.get("source_type", "page"),
                    channel_id=_get_source_target_channel(source),
                )
            if not dl:
                raise PipelineStageError(
                    "selected",
                    "SOURCE_DOWNLOAD_FAILED",
                    "Không tải được video nguồn. Với TikTok, đã thử TikWM và yt-dlp; "
                    "hãy kiểm tra lại link hoặc thử lại sau.",
                )

            if not is_vnego_source and self._check_hash_exists(dl["hash"], source):
                print(f"      ⏭️ Trùng file hash → skip")
                return "duplicate"

            # ── Chốt 1b: Băm Video thành Vector hình ảnh (512 chiều + 10 dHash vùng trung tâm) ──
            # Bắt ngay các video re-up bị nén lại, bị gắn thêm Frame/Logo khác hoặc cắt ngắn đầu/cuối
            computed_video_sig = None
            if not source.get("is_telegram_bot"):
                vid_dup, computed_video_sig = check_duplicate_video_vector(
                    dl["path"],
                    video_url=str(video.get("url") or ""),
                    channel_id=_get_source_target_channel(source),
                )
                if vid_dup.is_duplicate:
                    print(
                        f"      ⏭️ [Chống trùng Video Vector] {vid_dup.reason} "
                        f"(trùng với video đã làm: {vid_dup.matched_url}) → Bỏ qua ngay trước khi gửi ChatGPT!"
                    )
                    return "duplicate"

            # Ghi đè caption từ crawler (thường là "34K" / "8.5K") bằng title xịn từ yt-dlp
            if dl.get("title") and len(dl["title"]) > 5:
                real_title = str(dl["title"]).strip()
                parts = [p.strip() for p in real_title.split(" | ") if p.strip()]
                _stat_tokens = ("views", "lượt xem", "reactions", "lượt thích", "comments", "bình luận", "shares", "lượt chia sẻ")
                candidate_caption = ""
                for part in parts:
                    part_lower = part.lower()
                    if any(tok in part_lower for tok in _stat_tokens) and len(part.split()) <= 8:
                        continue
                    cleaned_part = clean_facebook_caption(part)
                    if cleaned_part:
                        candidate_caption = cleaned_part
                        break
                if not candidate_caption:
                    candidate_caption = clean_facebook_caption(real_title)
                if candidate_caption:
                    caption = candidate_caption
                    print(f"      📝 Tìm thấy Caption xịn: \"{caption[:80]}...\"")

            # Bỏ qua caption rác chỉ là số lượt xem ("8.5K", "244K", "1M", "310 nghìn"),
            # dọn "… Xem thêm", hashtag, link, emoji và lặp câu từ DOM/yt-dlp.
            caption = clean_facebook_caption(caption)

            # ── [1.5/6] Bóc tách lời thoại âm thanh bằng Faster-Whisper trước khi gửi AI ──
            # ChatGPT Web không tự nghe được âm thanh tiếng Việt của file MP4 đính kèm;
            # cần truyền Lời thoại Whisper thì AI mới đủ dữ kiện để viết kịch bản 70% bám lời thoại.
            whisper_transcript = ""
            if not keep_all:
                if video.get("pre_transcript") is not None:
                    whisper_transcript = str(video.get("pre_transcript") or "")
                    print(f"      🎙️ Dùng lại lời thoại Whisper đã bóc tách ({len(whisper_transcript.split())} từ)")
                else:
                    print("      🎙️ Đang bóc tách lời thoại âm thanh từ video (Faster-Whisper)...")
                    whisper_transcript = extract_transcript_from_media(
                        dl["path"], model_name="base", language="vi"
                    )

            # ── [2/6] AI Provider phân tích ──
            target_tiktok_id = _get_source_target_channel(source)
            operator_instruction = source.get("extra_content", "")
            evidence_pack = build_social_evidence_pack(
                source_type="facebook",
                source_url=video.get("url", ""),
                caption=caption,
                transcript=whisper_transcript,
                metadata={**video, **dl},
            )
            if keep_all:
                print("      🧷 [2/6] Mode GIỮ NGUYÊN TOÀN BỘ — bỏ qua AI phân tích.")
                ai_result = {
                    "title_tiktok": caption[:100],
                    "hook": "",
                    "script_voice": "",
                    "main_idea": caption[:150],
                    "have_frame": False,
                    "detected_competitor_frame_end_sec": None,
                    "should_make_video": True,
                    "scenes": [],
                    "tone": "Trung tính",
                    "quality_score": 7,
                }
            else:
                active_provider = get_configured_ai_provider().upper()
                print(f"      🤖 [2/6] {active_provider} phân tích video...")
                ai_result = analyze_video_content(
                    dl["path"],
                    caption,
                    is_tele_bot=source.get("is_telegram_bot", False),
                    extra_content=operator_instruction,
                    profile_id=target_tiktok_id,
                    edit_mode=edit_mode,
                    whisper_transcript=whisper_transcript,
                    hide_chrome=bool(source.get("hide_chrome", False)),
                )

            ai_was_unavailable = False
            if not ai_result:
                ai_was_unavailable = True
                if source.get("is_telegram_bot"):
                    print(f"      ℹ️ AI không khả dụng — dùng caption gốc")
                    ai_result = {
                        "title_tiktok": caption[:100],
                        "hook": caption[:80],
                        "script_voice": caption[:200],
                        "main_idea": caption[:150],
                        "have_frame": False,
                        "detected_competitor_frame_end_sec": None,
                        "should_make_video": True,
                        "scenes": [],
                    }
                else:
                    print("      ℹ️ AI không khả dụng — chuyển sang chế độ đọc Title/Hook + video gốc")
                    ai_result = {
                        "title_tiktok": "",
                        "hook": "",
                        "script_voice": "",
                        "main_idea": caption[:150],
                        "have_frame": False,
                        "detected_competitor_frame_end_sec": None,
                        "should_make_video": False,
                        "skip_reason": "AI không khả dụng — thiếu dữ liệu để viết bản tin đầy đủ",
                        "scenes": [],
                    }
            lifecycle.advance("scripted")

            editorial_profile = get_content_profile(
                target_tiktok_id,
                operator_instruction,
            )
            if hook_then_original:
                prepared_content = prepare_hook_content(
                    ai_result,
                    caption=caption,
                    channel_id=target_tiktok_id,
                    source_url=video["url"],
                )
            elif title_only:
                prepared_content = prepare_title_only_content(
                    ai_result,
                    caption=caption,
                    channel_id=target_tiktok_id,
                    source_url=video["url"],
                )
            else:
                prepared_content = prepare_content_with_single_repair(
                    ai_result,
                    source_type="facebook",
                    channel_id=target_tiktok_id,
                    source_url=video["url"],
                    profile=editorial_profile,
                    repair_callback=lambda instruction: analyze_video_content(
                        dl["path"],
                        caption,
                        is_tele_bot=source.get("is_telegram_bot", False),
                        extra_content=operator_instruction,
                        profile_id=target_tiktok_id,
                        repair_instruction=instruction,
                        edit_mode=edit_mode,
                        whisper_transcript=whisper_transcript,
                        hide_chrome=bool(source.get("hide_chrome", False)),
                    ),
                )
            ai_result = prepared_content.content
            if prepared_content.repair_attempts:
                repair_status = "đạt" if prepared_content.repaired else "chưa đạt"
                print(f"      🔧 Đã sửa kịch bản 1 lần: {repair_status}.")

            # ── Chốt chống trùng Vector cho nguồn Facebook & TikTok (sau khi ChatGPT trả về Title + Content) ──
            def _check_vector_duplicate() -> bool:
                if pass_through or source.get("is_telegram_bot"):
                    return False
                ai_title_for_vec = (
                    f"{ai_result.get('title_tiktok') or ''} | {ai_result.get('hook') or ''}"
                ).strip(" |")
                ai_content_for_vec = (
                    f"{ai_result.get('script_voice') or ''} {ai_result.get('main_idea') or ''} {caption}"
                ).strip()
                if not (ai_title_for_vec or ai_content_for_vec):
                    return False
                dup_story = check_duplicate_story(
                    title=ai_title_for_vec,
                    body=ai_content_for_vec,
                    url=str(video.get("url") or ""),
                    channel_id=target_tiktok_id,
                )
                if dup_story.is_duplicate:
                    dup_reason = (
                        f"Trùng nội dung Vector ({dup_story.reason}) với bài đã làm: "
                        f"'{dup_story.matched_title[:65]}' ({dup_story.matched_url})"
                    )
                    print(f"      ⏭️ [Chống trùng Vector FB/TikTok] {dup_reason} → Bỏ qua không làm lại!")
                    _append_quality_log(
                        "facebook",
                        source.get("source_name", ""),
                        int(ai_result.get("quality_score", 0) or 0),
                        "skip",
                        dup_reason,
                    )
                    return True
                return False

            if _check_vector_duplicate():
                return "skip"

            hook_fallback_active = False

            def _activate_low_data_hook_fallback(trigger_reason: str) -> bool:
                nonlocal ai_result, prepared_content, hook_then_original, title_script, intro_frame_clean_ai, hook_fallback_active
                if (
                    pass_through
                    or title_only
                    or source.get("is_telegram_bot")
                    or hook_fallback_active
                ):
                    return False
                rewrite_cb = None
                if not ai_was_unavailable:
                    rewrite_cb = lambda long_caption: analyze_video_content(
                        "",
                        long_caption,
                        is_tele_bot=False,
                        extra_content=operator_instruction,
                        profile_id=target_tiktok_id,
                        edit_mode=EDIT_MODE_HOOK_THEN_ORIGINAL,
                        whisper_transcript=whisper_transcript,
                        hide_chrome=bool(source.get("hide_chrome", False)),
                    )
                fallback = build_low_data_hook_fallback(
                    ai_result,
                    caption=caption,
                    channel_id=target_tiktok_id,
                    source_url=video["url"],
                    rewrite_hook_callback=rewrite_cb,
                )
                if not fallback:
                    return False
                prepared_content, strategy = fallback
                ai_result = prepared_content.content
                hook_then_original = True
                title_script = False
                intro_frame_clean_ai = False
                hook_fallback_active = True
                strategy_labels = {
                    "short_caption_direct": "Title ngắn → lấy trực tiếp title bài làm Hook",
                    "long_caption_ai_hook": "Title dài → dùng Hook AI đã biến tấu",
                    "long_caption_ai_title": "Title dài → dùng tiêu đề gọn AI đã biến tấu",
                    "long_caption_rewritten_by_ai": "Title dài → AI biến tấu lại thành Hook",
                    "long_caption_condensed": "Title dài → tự động rút gọn thành Hook",
                    "no_caption_ai_hook": "Không có caption → dùng Hook AI nhận diện từ video",
                    "no_caption_ai_title": "Không có caption → dùng tiêu đề AI nhận diện từ video",
                }
                label = strategy_labels.get(strategy, strategy)
                print(
                    f"      🪄 [Thiếu dữ liệu → Chế độ Hook + Video gốc] ({label})\n"
                    f"         ↳ Lý do ban đầu: {str(trigger_reason)[:140]}\n"
                    f"         ↳ Hook cho Voice AI đọc: \"{ai_result.get('hook', '')}\""
                )
                return True

            should_make_video = ai_result.get("should_make_video", True)
            if source.get("is_telegram_bot"):
                should_make_video = True

            topic_fit = ai_result.get("topic_fit", True)
            if not pass_through and not source.get("is_telegram_bot") and (str(topic_fit).lower() == "false" or not topic_fit):
                topic_fit_reason = ai_result.get("topic_fit_reason") or ai_result.get("skip_reason", "")
                if is_low_data_reason(topic_fit_reason) and _activate_low_data_hook_fallback(topic_fit_reason):
                    if _check_vector_duplicate():
                        return "skip"
                    should_make_video = True
                else:
                    print(f"      ⏭️ Video không đúng định vị kênh → skip. {topic_fit_reason}")
                    _append_quality_log("facebook", source.get("source_name", ""), int(ai_result.get("quality_score", 0)), "skip", topic_fit_reason)
                    return "skip"

            # Ép kiểu an toàn (nếu ChatGPT trả về chuỗi "false" hoặc boolean False)
            if not pass_through and (str(should_make_video).lower() == "false" or not should_make_video):
                skip_reason = ai_result.get("skip_reason", "")
                if _activate_low_data_hook_fallback(skip_reason or "AI đánh giá thiếu dữ liệu"):
                    if _check_vector_duplicate():
                        return "skip"
                else:
                    print(f"      ⏭️ AI đánh giá: KHÔNG NÊN làm video này. {f'Lý do: {skip_reason}' if skip_reason else ''}")
                    return "skip"

            if not pass_through and not prepared_content.report.passed:
                validation_reason = summarize_validation(prepared_content.report)
                if _activate_low_data_hook_fallback(validation_reason):
                    if _check_vector_duplicate():
                        return "skip"
                else:
                    print(
                        f"      ⏭️ ContentValidator không đạt → skip. "
                        f"{validation_reason}"
                    )
                    _append_quality_log(
                        "facebook",
                        source.get("source_name", ""),
                        int(ai_result.get("quality_score", 0)),
                        "skip",
                        validation_reason,
                    )
                    return "skip"
            print(
                f"      ✅ ContentValidator: "
                f"{prepared_content.report.content_score}/100"
            )

            evidence_report = guard_evidence(
                ai_result,
                source_type="facebook",
                source_url=video["url"],
                source_text=evidence_pack.source_text,
                profile=editorial_profile,
            )
            # Mode 3 (chỉ tiêu đề) & chế độ Hook + Video gốc không có full script/beats
            # nên 2 guard thiết kế cho bản tin đầy đủ sẽ chặn oan (VISUAL_BEATS_MISSING).
            if not EVIDENCE_GUARD_ENABLED or pass_through or title_only or hook_then_original:
                print("      ⏭️ EvidenceGuard bỏ qua (tắt hoặc chế độ Hook/Tiêu đề + Video gốc).")
            elif not evidence_report.passed:
                evidence_reason = summarize_evidence(evidence_report)
                if _activate_low_data_hook_fallback(evidence_reason):
                    if _check_vector_duplicate():
                        return "skip"
                else:
                    print(f"      ⏭️ EvidenceGuard không đạt → skip. {evidence_reason}")
                    _append_quality_log(
                        "facebook",
                        source.get("source_name", ""),
                        int(ai_result.get("quality_score", 0)),
                        "skip",
                        evidence_reason,
                    )
                    return "skip"
            else:
                print(f"      ✅ EvidenceGuard: {evidence_report.score}/100")

            visual_report = guard_visual_grounding(
                ai_result,
                source_type="facebook",
                source_text=evidence_pack.source_text,
            )
            if not pass_through and not title_only and not hook_then_original and not visual_report.passed:
                visual_reason = summarize_visual_grounding(visual_report)
                if _activate_low_data_hook_fallback(visual_reason):
                    if _check_vector_duplicate():
                        return "skip"
                else:
                    print(f"      ⏭️ VisualGrounding không đạt → skip. {visual_reason}")
                    _append_quality_log(
                        "facebook",
                        source.get("source_name", ""),
                        int(ai_result.get("quality_score", 0)),
                        "skip",
                        visual_reason,
                    )
                    return "skip"
            print(f"      ✅ VisualGrounding: {visual_report.score}/100")

            # Quality gate: bỏ qua video chất lượng thấp
            social_report = evaluate_social_quality(
                ai_result,
                source_type="facebook",
                validation_report=prepared_content.report,
                evidence_report=evidence_report,
                visual_report=visual_report,
                rights_report=rights,
                evidence_pack=evidence_pack.to_dict(),
                frame_mode=bool(ai_result.get("have_frame")),
                threshold=int(os.environ.get("SOCIAL_QUALITY_THRESHOLD", "70")),
            )
            if (
                not social_report.passed
                and not pass_through
                and not source.get("is_telegram_bot")
                and not hook_then_original
                and not hook_fallback_active
            ):
                social_reason = summarize_social_quality(social_report)
                if _activate_low_data_hook_fallback(social_reason):
                    if _check_vector_duplicate():
                        return "skip"
                else:
                    print(f"      Social Quality Gate: {social_reason}")
                    _append_quality_log(
                        "facebook",
                        source.get("source_name", ""),
                        int(ai_result.get("quality_score", 0)),
                        "skip",
                        social_reason,
                        editorial_score=social_report.score,
                        ai_quality_score=int(ai_result.get("quality_score", 0) or 0),
                        quality_breakdown=social_report.breakdown,
                    )
                    return "skip"
            quality_score = int(ai_result.get("quality_score", 5))
            skip_reason = ai_result.get("skip_reason", "")
            quality_threshold = int(os.environ.get("QUALITY_THRESHOLD", "6"))
            # Legacy AI self-score is retained for telemetry only; the social
            # gate above is the decision authority.
            if False and not source.get("is_telegram_bot") and quality_score < quality_threshold:
                print(f"      ⏭️ Quality score {quality_score}/10 dưới ngưỡng {quality_threshold} → skip. {f'Lý do: {skip_reason}' if skip_reason else ''}")
                _append_quality_log("facebook", source.get("source_name", ""), quality_score, "skip", skip_reason)
                return "skip"
            print(f"      ✅ Quality score: {quality_score}/10")
            lifecycle.advance("validated")
            _append_quality_log(
                "facebook", source.get("source_name", ""), quality_score,
                "validated", stage="validated", item_id=video.get("url", ""),
                source_url=video.get("url", ""),
                editorial_score=social_report.score,
                ai_quality_score=quality_score,
                quality_breakdown=social_report.breakdown,
            )

            hook = str(ai_result.get("hook", "") or "").strip()
            script_voice = str(ai_result.get("script_voice", "") or "").strip()
            
            # Xử lý trường hợp AI trả về script_voice bị lặp lại hook ở đầu
            if hook and script_voice:
                hook_clean = ''.join(c for c in hook.lower() if c.isalnum() or c.isspace()).strip()
                script_clean = ''.join(c for c in script_voice.lower() if c.isalnum() or c.isspace()).strip()
                
                if hook_clean and script_clean.startswith(hook_clean):
                    hook_words = hook.split()
                    script_words = script_voice.split()
                    if len(script_words) > len(hook_words):
                        script_voice = " ".join(script_words[len(hook_words):]).strip()
                        while script_voice and script_voice[0] in ".,!?:; -":
                            script_voice = script_voice[1:].strip()
                        if script_voice:
                            script_voice = script_voice[0].upper() + script_voice[1:]
                            
            title = str(ai_result.get("title_tiktok", "") or "").strip()
            # Nếu provider không trả hook, vẫn phải đọc được câu mở đầu từ
            # tiêu đề thay vì âm thầm dựng intro im lặng.
            if not hook and title:
                hook = title
            # Kênh bật force_full_frame (channels_config.json) luôn phủ frame
            # thương hiệu xuyên suốt, bất kể AI phán video nguồn là "quay thật"
            # hay phát hiện mốc frame đối thủ.
            channel_force_frame = bool(source.get("force_full_frame"))
            detected_competitor_frame = bool(ai_result.get("have_frame", False))
            cv_frame_detected = False
            if not pass_through and not (
                channel_force_frame
                and not (hook_then_original or title_script or title_only)
            ):
                try:
                    from shared.core.frame_detector import cross_check_have_frame

                    final_hf, final_end, cv_res, tag = cross_check_have_frame(
                        dl["path"],
                        ai_have_frame=detected_competitor_frame,
                        ai_frame_end_sec=ai_result.get("detected_competitor_frame_end_sec"),
                    )
                    if tag in ("cv_override_to_true", "cv_override_to_false"):
                        print(
                            f"      🔄 Kiểm chéo 2 chiều (ChatGPT={detected_competitor_frame} → OpenCV={final_hf}, "
                            f"tag={tag}, conf={cv_res.confidence:.2f}): {cv_res.reason}"
                        )
                    detected_competitor_frame = final_hf
                    cv_frame_detected = bool(cv_res.has_frame and cv_res.confidence >= 0.55)
                    ai_result["have_frame"] = final_hf
                    if final_hf:
                        ai_result["detected_competitor_frame_end_sec"] = final_end
                except Exception as cv_err:
                    print(f"      ⚠️ OpenCV kiểm chéo 2 chiều lỗi ({cv_err}) → giữ theo ChatGPT")

            if channel_force_frame and not (
                pass_through or hook_then_original or title_script or title_only
            ):
                have_frame = True
                print("      🖼️ Kênh bật force_full_frame → ép render CÓ FRAME xuyên suốt")
            else:
                have_frame = (
                    False if (hook_then_original or title_script or title_only)
                    else detected_competitor_frame
                )
            tone = ai_result.get("tone", "Trung tính").strip()
            music_mood = ai_result.get("music_mood")
            music_energy = ai_result.get("music_energy", 2)
            is_sensitive = ai_result.get("is_sensitive", False)

            print(
                f"      📋 have_frame={have_frame} | tone={tone} | "
                f"music_mood={music_mood or 'auto'} | energy={music_energy}"
            )

            # Đọc Voice config chung từ global_voice_settings.json
            voice_config = {}
            settings_path = os.path.join(APP_DIR, "data", "global_voice_settings.json")
            if os.path.exists(settings_path):
                try:
                    with open(settings_path, "r", encoding="utf-8") as fs:
                        voice_config = json.load(fs)
                except:
                    pass

            channel_voice_speed = get_channel_voice_speed(
                target_tiktok_id,
                story_type=ai_result.get("story_type", ""),
                tone=ai_result.get("tone", ""),
                is_sensitive=bool(ai_result.get("is_sensitive", False)),
            )
            channel_dir = os.path.join(PROJECT_ROOT, "assets", "channels", target_tiktok_id)
            channel_voice_path = os.path.join(channel_dir, "voice_config.json")
            try:
                if os.path.exists(channel_voice_path):
                    with open(channel_voice_path, "r", encoding="utf-8") as fs:
                        channel_voice_config = json.load(fs)
                    if isinstance(channel_voice_config, dict):
                        voice_config.update(channel_voice_config)
            except Exception as voice_config_error:
                print(f"      ⚠️ Không đọc được cấu hình voice kênh: {voice_config_error}")
            channel_voice_speed = TARGET_VOICE_SPEED

            # Chọn Voice ID dựa trên tone
            selected_voice_id = voice_config.get(tone)
            
            # Nếu không cấu hình giọng cho tone này, lùi về dùng giọng Trung tính
            if not selected_voice_id:
                selected_voice_id = voice_config.get("Trung tính")
                
            # Nếu chưa cấu hình cả giọng Trung tính, lùi về mặc định hệ thống
            if not selected_voice_id:
                selected_voice_id = VOICE_PROFILE_ID
                
            print(f"      🎵 Chọn Voice ID: {selected_voice_id} | Speed: {channel_voice_speed}")
            print(
                f"      📝 Hook voice: {len(hook.split())} từ, {len(hook)} ký tự | "
                f"Script voice: {len(script_voice.split())} từ, {len(script_voice)} ký tự | "
                f"Nội dung hook: {hook[:180]}"
            )

            # ── [3/6] Tạo voice ──
            # Luôn tạo voice cho hook (cột E)
            print(f"      🗣️ [3/6] Tạo voice hook: \"{hook[:50]}...\"")
            hook_voice_path = None
            script_voice_path = None

            if hook and not pass_through:
                try:
                    hook_voice_path = create_voice_full_pipeline(
                        text=hook, save_dir=work_dir,
                        filename=f"hook_{job_id}.wav",
                        profile_id=selected_voice_id,
                        speed=channel_voice_speed,
                    )
                    if hook_voice_path and os.path.exists(hook_voice_path):
                        print(
                            f"      ✅ Hook voice OK: "
                            f"{os.path.getsize(hook_voice_path) / 1024:.0f}KB, "
                            f"{probe_audio_duration(hook_voice_path):.2f}s"
                        )
                    else:
                        hook_voice_path = None
                except Exception as e:
                    print(f"      ⚠️ Hook voice lỗi: {e}")

            # Nếu CÓ FRAME (hoặc mode title+script / intro_frame_clean_ai) → tạo voice script
            # Nếu pass-through → không tạo voice nào
            if not pass_through and (have_frame or title_script or intro_frame_clean_ai) and script_voice:
                print(f"      🗣️ Tạo voice script (cột C): \"{script_voice[:50]}...\"")
                try:
                    script_voice_path = create_voice_full_pipeline(
                        text=script_voice, save_dir=work_dir,
                        filename=f"script_{job_id}.wav",
                        profile_id=selected_voice_id,
                        speed=channel_voice_speed,
                    )
                    if script_voice_path and os.path.exists(script_voice_path):
                        print(
                            f"      ✅ Script voice OK: "
                            f"{os.path.getsize(script_voice_path) / 1024:.0f}KB, "
                            f"{probe_audio_duration(script_voice_path):.2f}s"
                        )
                    else:
                        script_voice_path = None
                except Exception as e:
                    print(f"      ⚠️ Script voice lỗi: {e}")
            # Không được dựng video nếu một đoạn lời đã yêu cầu nhưng TTS
            # không tạo được. Trước đây nhánh KHÔNG FRAME vẫn đi tiếp với
            # anullsrc, nên người xem nghe được vài chữ hoặc hoàn toàn im ở
            # câu mở đầu.
            if hook and not hook_voice_path and not pass_through:
                raise PipelineStageError(
                    "voiced", "TTS_FAILED",
                    "Không tạo được hook voice; dừng trước khi dựng intro bị mất tiếng.",
                )
            if (have_frame or title_script or intro_frame_clean_ai) and script_voice and not script_voice_path:
                raise PipelineStageError(
                    "voiced", "TTS_FAILED",
                    "Không tạo được script voice cho video.",
                )
            if (have_frame or title_script or intro_frame_clean_ai) and not hook_voice_path and not script_voice_path:
                raise PipelineStageError(
                    "voiced", "TTS_FAILED",
                    "Chế độ voice AI nhưng không tạo được voice.",
                )
            if (hook_then_original or title_only) and not hook_voice_path:
                raise PipelineStageError(
                    "voiced",
                    "TTS_FAILED",
                    "Chế độ intro voice tiêu đề bắt buộc phải tạo được voice hook.",
                )
            lifecycle.advance("voiced")

            # ── [4/6] Dựng video ──
            if pass_through:
                print("      🧷 [4/6] Mode GIỮ NGUYÊN: chuẩn hóa video gốc về spec upload...")
                conform_output = os.path.join(work_dir, f"passthrough_{job_id}.mp4")
                render_result = conform_video_passthrough(
                    dl["path"], conform_output, work_dir=work_dir,
                )
            elif title_script:
                print("      🎬 [4/6] Dựng video (mode: TIÊU ĐỀ + KỊCH BẢN)...")
                # Intro = voice tiêu đề; thân = voice script. AI thỉnh thoảng
                # trả script rỗng — khi đó lùi về thân dùng voice tiêu đề
                # làm tiếng chính (bỏ intro) thay vì fail cả video.
                if script_voice_path:
                    body_voice_file = script_voice_path
                    body_narration = script_voice.strip()
                    intro_voice_for_render = hook_voice_path or ""
                elif hook_voice_path:
                    body_voice_file = hook_voice_path
                    body_narration = hook.strip() or title.strip()
                    intro_voice_for_render = ""
                    print("      ⚠️ AI không sinh kịch bản — dùng voice tiêu đề cho toàn video, bỏ intro.")
                else:
                    body_voice_file = ""
                    body_narration = ""
                    intro_voice_for_render = ""
                body_voice_duration = 0.0
                if body_voice_file:
                    body_voice_duration = probe_audio_duration(body_voice_file) or 0.0
                subtitle_ass_path = os.path.join(work_dir, f"subtitle_{job_id}.ass")
                if body_narration:
                    generate_text_ass(
                        body_narration,
                        subtitle_ass_path,
                        max(body_voice_duration, 1.0),
                    )
                else:
                    subtitle_ass_path = ""
                # Intro giống mode thường: frame kênh + chữ tiêu đề + voice.
                is_tele_src = source.get("is_telegram_bot", False)
                raw_title_frame = source.get("title_frame_path")
                intro_frame_path = (
                    _download_asset_safe("frame", raw_title_frame)
                    if is_tele_src
                    else (raw_title_frame or FRAME_PATH)
                )
                intro_font_path = _download_asset_safe(
                    "font", source.get("font_path")
                ) if is_tele_src else source.get("font_path")
                if not intro_font_path or not os.path.exists(intro_font_path):
                    intro_font_path = os.path.join(
                        PROJECT_ROOT, "assets", "font", "RobotoCondensed-Bold.ttf"
                    )
                text_cfg = resolve_text_settings(source, target_tiktok_id)
                try:
                    intro_y1 = float(text_cfg.get("text_y1", 0) or 0)
                except (TypeError, ValueError):
                    intro_y1 = 0.0
                intro_text_config = {
                    "text": title,
                    "font_path": intro_font_path,
                    "font_size": text_cfg.get("text_size", 65),
                    "x": text_cfg.get("text_x", 65),
                    "y": int(1920 * intro_y1) if intro_y1 > 0 else 1230,
                    "color": (
                        str(text_cfg.get("text_color") or "white").strip() or "white"
                    ),
                    "manual_position": (
                        str(text_cfg.get("text_position_mode", "manual")).lower()
                        == "manual"
                    ),
                }
                title_script_output = os.path.join(work_dir, f"final_{job_id}.mp4")
                render_result = create_video_title_script_mode(
                    source_video=dl["path"],
                    voice_paths=[body_voice_file] if body_voice_file else [],
                    output_path=title_script_output,
                    subtitle_ass_path=subtitle_ass_path,
                    work_dir=work_dir,
                    intro_voice_path=intro_voice_for_render,
                    intro_frame_path=intro_frame_path or "",
                    intro_text_config=intro_text_config,
                    body_frame_path=intro_frame_path or "",
                )
            elif intro_frame_clean_ai and script_voice_path and os.path.exists(script_voice_path):
                print("      🎬 [4/6] Dựng video (mode: INTRO CÓ FRAME + BODY VIDEO SẠCH VOICE SCRIPT AI)...")
                render_result = self._edit_video_no_frame(
                    source_video=dl["path"],
                    hook_voice_path=hook_voice_path,
                    hook_text=hook or title,
                    title_text=title,
                    work_dir=work_dir, job_id=job_id,
                    source=source, tone=tone,
                    music_mood=music_mood, music_energy=music_energy,
                    is_sensitive=is_sensitive, channel_id=target_tiktok_id,
                    beats=ai_result.get("beats"),
                    preserve_full_source_audio=False,
                    title_on_body=False,
                    body_start_sec=0.0,
                    body_frame_path="",
                    body_voice_path=script_voice_path,
                )
            else:
                mode_name = "CÓ FRAME" if have_frame else "KHÔNG FRAME"
                print(f"      🎬 [4/6] Dựng video (mode: {mode_name})...")

                if have_frame:
                    render_result = self._edit_video_with_frame(
                        source_video=dl["path"],
                        hook_voice_path=hook_voice_path,
                        script_voice_path=script_voice_path,
                        title=title, hook_text=hook,
                        work_dir=work_dir, job_id=job_id,
                        source=source, tone=tone,
                        music_mood=music_mood, music_energy=music_energy,
                        is_sensitive=is_sensitive, channel_id=target_tiktok_id,
                        beats=ai_result.get("beats"), script_text=script_voice,
                        subtitle_style=ai_result.get(
                            "subtitle_style", "keyword_highlight",
                        ),
                        frame_end_sec=(
                            None if channel_force_frame
                            else ai_result.get(
                                "detected_competitor_frame_end_sec"
                            )
                        ),
                    )
                else:
                    no_frame_body_start_sec = 0.0
                    no_frame_disable_music = False
                    no_frame_body_frame_path = (
                        _download_asset_safe(
                            "frame", source.get("content_frame_path")
                        )
                        if channel_force_frame and title_only else ""
                    )
                    # Nếu bài chạy nhánh hook_then_original / title_only nhưng video gốc
                    # CÓ FRAME đối thủ (vd mất frame ở giây thứ 9), KHÔNG được ghép từ 0.0s
                    # (sẽ làm lộ frame đối thủ!). Phải lấy intro của họ che bằng Frame kênh,
                    # rồi cắt phần Body từ đúng điểm mất frame trở đi (hoặc phủ Frame nếu
                    # frame đối thủ chạy suốt video).
                    if detected_competitor_frame and (hook_then_original or title_only):
                        raw_end = ai_result.get("detected_competitor_frame_end_sec")
                        parsed_end = None
                        if raw_end not in (None, ""):
                            try:
                                parsed_end = float(raw_end)
                            except (TypeError, ValueError):
                                parsed_end = None
                        source_dur = _get_duration(dl["path"])
                        if parsed_end is not None and parsed_end >= 0 and source_dur > 0:
                            margin_sec = 0.35 if cv_frame_detected else 1.0
                            cut_time = min(source_dur, parsed_end + margin_sec)
                            if cut_time < source_dur * (2 / 3):
                                no_frame_body_start_sec = cut_time
                                no_frame_disable_music = True
                                print(
                                    f"      ✂️ [Hook + Video gốc | CÓ FRAME ĐỐI THỦ] Mất frame tại {parsed_end:.2f}s "
                                    f"→ Intro che Frame kênh, Body cắt từ {cut_time:.2f}s/{source_dur:.2f}s giữ tiếng gốc"
                                )
                            else:
                                no_frame_body_frame_path = (
                                    _download_asset_safe("frame", source.get("content_frame_path"))
                                    or _download_asset_safe("frame", source.get("title_frame_path"))
                                    or (FRAME_PATH if os.path.exists(FRAME_PATH) else "")
                                ) or ""
                                print(
                                    f"      🖼️ [Hook + Video gốc | FRAME ĐỐI THỦ SUỐT VIDEO] Mốc cắt {cut_time:.2f}s >= 2/3 video "
                                    f"→ phủ Frame thương hiệu cho Body để che frame đối thủ"
                                )
                        else:
                            no_frame_body_frame_path = (
                                _download_asset_safe("frame", source.get("content_frame_path"))
                                or _download_asset_safe("frame", source.get("title_frame_path"))
                                or (FRAME_PATH if os.path.exists(FRAME_PATH) else "")
                            ) or ""
                            print(
                                "      🖼️ [Hook + Video gốc | CÓ FRAME ĐỐI THỦ] Không rõ mốc mất frame "
                                "→ phủ Frame thương hiệu cho Body để che frame đối thủ"
                            )

                    render_result = self._edit_video_no_frame(
                        source_video=dl["path"],
                        hook_voice_path=hook_voice_path,
                        hook_text=hook or title,
                        title_text=title,
                        work_dir=work_dir, job_id=job_id,
                        source=source, tone=tone,
                        music_mood=music_mood, music_energy=music_energy,
                        is_sensitive=is_sensitive, channel_id=target_tiktok_id,
                        beats=ai_result.get("beats"),
                        preserve_full_source_audio=(
                            hook_then_original or title_only
                        ),
                        # Nếu Body không phủ frame thì không lặp text;
                        # nếu Body có phủ frame thương hiệu (VD: che frame đối thủ chạy suốt video)
                        # thì BẮT BUỘC giữ chữ tiêu đề trên frame Body để tránh frame rỗng không chữ.
                        title_on_body=bool(no_frame_body_frame_path),
                        body_start_sec=no_frame_body_start_sec,
                        disable_music=no_frame_disable_music,
                        body_frame_path=no_frame_body_frame_path,
                    )

            final_path = (
                render_result.get("final_path")
                if isinstance(render_result, dict) else render_result
            )
            watermark_still_detected = (
                bool(render_result.get("watermark_detected"))
                if isinstance(render_result, dict) else False
            )

            if not final_path or not os.path.exists(final_path):
                render_error = (
                    render_result.get("error", "")
                    if isinstance(render_result, dict) else ""
                )
                raise PipelineStageError(
                    "rendered", "RENDER_FAILED",
                    "Renderer không tạo ra file MP4."
                    + (f" Chi tiết: {render_error}" if render_error else ""),
                )
            lifecycle.advance("rendered")

            subtitle_ass_path = os.path.join(work_dir, f"subtitle_{job_id}.ass")
            qa_result = run_video_qa(
                final_path,
                subtitle_ass_path=(
                    subtitle_ass_path if os.path.exists(subtitle_ass_path) else ""
                ),
                watermark_detected=watermark_still_detected,
            )
            real_blocking, downgraded_qa = filter_qa_blocking_errors(
                qa_result.blocking_errors,
                preserve_original_audio=(
                    hook_then_original or title_only or pass_through
                ),
            )
            if real_blocking:
                raise PipelineStageError(
                    "qa_passed",
                    real_blocking[0],
                    "VideoQA chặn upload: " + ", ".join(real_blocking),
                )
            if downgraded_qa:
                print(
                    "         ⚠️ Cảnh báo VideoQA (cho phép tiếp tục do đã blur watermark "
                    f"hoặc giữ video/âm thanh gốc): {', '.join(downgraded_qa)}"
                )
            lifecycle.advance("qa_passed")
            _append_quality_log(
                "facebook", source.get("source_name", ""), quality_score,
                "qa_passed", stage="qa_passed", item_id=video.get("url", ""),
                qa=qa_result.to_dict(),
            )

            # Mặc định cả Page và Group đều upload thẳng lên Google Drive & Google Sheet
            # (chỉ dừng chờ duyệt thủ công nếu bật FACEBOOK_GROUP_REQUIRE_REVIEW=true).
            require_group_review = str(
                os.environ.get("FACEBOOK_GROUP_REQUIRE_REVIEW", "false")
            ).strip().lower() in {"1", "true", "yes", "on"}
            if source.get("source_type") == SOURCE_TYPE_GROUP and require_group_review:
                review_id = stage_group_review(
                    supabase,
                    source,
                    video,
                    dl,
                    ai_result,
                    final_path,
                    record_id=record_id,
                )
                _append_quality_log(
                    "facebook_group",
                    source.get("source_name", ""),
                    quality_score,
                    "pending_review",
                    stage="pending_review",
                    item_id=video.get("url", ""),
                    review_id=review_id,
                    qa=qa_result.to_dict(),
                )
                print(f"      🕵️ [Group] Đã đưa vào hàng chờ duyệt: {review_id}")
                print("      ⛔ [Group] Chờ duyệt trên Web Hub trước khi đẩy lên Google Drive/Google Sheet.")
                try:
                    saved_title = (
                        f"{ai_result.get('title_tiktok') or ''} | {ai_result.get('hook') or ''}"
                    ).strip(" |")
                    saved_body = (
                        f"{ai_result.get('script_voice') or ''} {ai_result.get('main_idea') or ''} {caption}"
                    ).strip()
                    if saved_title or saved_body:
                        record_processed_story(
                            title=saved_title,
                            body=saved_body,
                            url=str(video.get("url") or ""),
                            channel_id=target_tiktok_id,
                        )
                    if computed_video_sig or dl.get("path"):
                        record_processed_video_vector(
                            computed_video_sig or dl["path"],
                            video_url=str(video.get("url") or ""),
                            channel_id=target_tiktok_id,
                            title=saved_title,
                        )
                    from shared.core.production_ledger import record_production_item
                    record_production_item(
                        channel_id=target_tiktok_id,
                        source_type="facebook_group",
                        source_name=str(source.get("source_name") or ""),
                        source_url=str(video.get("url") or ""),
                        title_tiktok=str(ai_result.get("title_tiktok") or ""),
                        hook=str(ai_result.get("hook") or ""),
                        script_voice=str(ai_result.get("script_voice") or ""),
                        story_type=str(ai_result.get("story_type") or ""),
                        hook_type=str(ai_result.get("hook_type") or ""),
                        tone=str(ai_result.get("tone") or ""),
                        music_mood=str(ai_result.get("music_mood") or ""),
                        edit_mode="hook_then_original" if hook_then_original else str(edit_mode or ""),
                        have_frame=bool(have_frame or detected_competitor_frame),
                        duration_sec=float(getattr(qa_result, "duration", 0.0) or 0.0),
                        experiment_id=str(ai_result.get("experiment_id") or ""),
                        experiment_variant=str(ai_result.get("experiment_variant") or ""),
                    )
                except Exception:
                    pass
                try:
                    if os.path.exists(work_dir):
                        shutil.rmtree(work_dir)
                    if dl.get("path") and os.path.exists(dl["path"]):
                        os.remove(dl["path"])
                    print("      ✅ Đã dọn file nguồn/tạm; giữ lại 1 MP4 chờ duyệt.")
                except Exception as cleanup_error:
                    print(f"      ⚠️ Dọn file tạm chưa hết: {cleanup_error}")
                return "pending_review"

            # ── [5/6] Không cần duyệt → Upload thẳng Google Drive & Google Sheet ──
            src_kind_label = "Group" if source.get("source_type") == SOURCE_TYPE_GROUP else "Page/Fanpage"
            print(f"      🚀 [{src_kind_label}] Không cần duyệt → Đang upload thẳng lên Google Drive & Google Sheet để chờ đăng...")
            from shared.modules.upload_drive import upload_video_to_drive
            try:
                drive_link = upload_video_to_drive(final_path, GDRIVE_FOLDER_ID)
            except Exception as error:
                raise PipelineStageError(
                    "uploaded", "UPLOAD_FAILED", f"Lỗi upload Drive: {error}",
                ) from error
            if not drive_link:
                raise PipelineStageError(
                    "uploaded", "UPLOAD_FAILED",
                    "Upload video lên Google Drive thất bại hoặc link trống.",
                )
            lifecycle.advance("uploaded")
            _append_quality_log(
                "facebook", source.get("source_name", ""), quality_score,
                "uploaded", stage="uploaded", item_id=video.get("url", ""),
                qa=qa_result.to_dict(),
            )

            # ── [6/6] Ghi dữ liệu khi đã hoàn tất mọi bước thành công ──
            print(f"      📊 [6/6] Lưu kết quả lên Google Sheet & Database...")
            
            # 1. Lưu Google Sheet
            # Quy tắc tuyệt đối: Sheet 'facebook' CHỈ dành cho kênh Adsupnews;
            # mọi kênh khác (adsup_sport, taichinh24444h, gbn.car.24h, showbiz124h, tintucthammy24h...)
            # bắt buộc ghi vào Sheet 'tổng'.
            target_channel = _get_source_target_channel(source)
            sheet_type = source.get("sheet_type")
            write_to_tong = (str(target_channel or "").strip() != "Adsupnews") or (sheet_type == "tong")
            if write_to_tong:
                from shared.services.sheet_api import save_to_sheet, update_final_result
                SHEET_URL_TONG = _env("GOOGLE_SHEET_URL", _env("SHEET_URL", "https://script.google.com/macros/s/AKfycbyW2cMY-3kh2qUMWwc2Tta8BrqrZY1mZLhDyQ1i8G94J9QX7LCr7LY2Brri54PVWmcC/exec"))
                sheet_result = save_to_sheet(
                    script_url=SHEET_URL_TONG,
                    link=video["url"],
                    title=ai_result.get("hook", "") or ai_result.get("title_tiktok", ""),
                    script=ai_result.get("script_voice", ""),
                    combined_hints=ai_result.get("hook", ""),
                    original_video=video.get("video_id", "") or source.get("source_name", ""),
                    title_tiktok=ai_result.get("title_tiktok", ""),
                    tiktok_id=target_channel,
                    file_path=drive_link,
                )
                sheet_row = sheet_result.get("row") if isinstance(sheet_result, dict) else None
                if sheet_row:
                    update_final_result(SHEET_URL_TONG, sheet_row, drive_link)
                    print(f"      ✅ Đã ghi Sheet 'tổng' dòng {sheet_row} (kênh {target_channel})")
                    if source.get("is_telegram_bot"):
                        # Đối với sheet tổng chạy từ telebot, cột M phải là đăng ngay lập tức
                        update_fb_status_m(sheet_row, "đăng ngay lập tức", sheet_name="tổng")
                        try:
                            from shared.services.tool_tk_webhook import notify_new_video
                            if notify_new_video(
                                channel_id=target_channel,
                                row_index=sheet_row,
                                title=ai_result.get("title_tiktok", ""),
                                drive_link=drive_link,
                            ):
                                print(f"      📮 Đã gửi tool_tk đăng ngay (kênh {target_channel}).")
                        except Exception as tooltk_err:
                            print(f"      ⚠️ ToolTK webhook bỏ qua: {tooltk_err}")
                    else:
                        print(
                            f"      ✅ [{src_kind_label}] Đã ghi thẳng lên Sheet 'tổng' dòng {sheet_row} "
                            f"(kênh {target_channel} — chờ Tool TikTok đến lịch tự đăng)."
                        )
            else:
                sheet_result = save_fb_to_sheet(
                    ai_result=ai_result,
                    video_url=video["url"],
                    source_name=source.get("source_name", ""),
                    id_tiktok=target_channel,
                )
                sheet_row = sheet_result.get("row") if sheet_result else None
                
                if sheet_row:
                    update_fb_status(sheet_row, "uploaded")
                    update_fb_drive_link(sheet_row, drive_link)
                    update_fb_finished_time(sheet_row, datetime.now().strftime("%Y-%m-%d %H:%M:%S"))
                    if source.get("is_telegram_bot"):
                        update_fb_status_m(sheet_row, "đăng ngay lập tức")
                        print(f"      ✅ Đã đẩy link Drive vào Sheet 'facebook' dòng {sheet_row} (Telegram: đăng ngay)")
                        try:
                            from shared.services.tool_tk_webhook import notify_new_video
                            if notify_new_video(
                                channel_id=target_channel,
                                row_index=sheet_row,
                                title=ai_result.get("title_tiktok", ""),
                                drive_link=drive_link,
                            ):
                                print(f"      📮 Đã gửi tool_tk đăng ngay (kênh {target_channel}).")
                        except Exception as tooltk_err:
                            print(f"      ⚠️ ToolTK webhook bỏ qua: {tooltk_err}")
                    else:
                        print(
                            f"      ✅ [{src_kind_label}] Đã ghi thẳng lên Sheet 'facebook' dòng {sheet_row} "
                            f"(kênh {target_channel}, trạng thái 'uploaded' — chờ Tool TikTok đến lịch tự đăng)."
                        )

            # 2. Hoàn tất claim đã đặt trước khi xử lý. Không insert mới ở
            # đây vì Drive có thể đã upload trước khi database trả lỗi.
            if record_id:
                self._finalize_video_record(
                    source,
                    record_id,
                    dl,
                    ai_result,
                    final_path,
                    drive_link=drive_link,
                    sheet_row=sheet_row,
                )
                print(f"      ✅ Đã cập nhật record Supabase ID: {record_id}")

            # Lưu Vector Title + Content của video Facebook/TikTok vào kho sau khi đã làm thành công 100%
            try:
                saved_title = (
                    f"{ai_result.get('title_tiktok') or ''} | {ai_result.get('hook') or ''}"
                ).strip(" |")
                saved_body = (
                    f"{ai_result.get('script_voice') or ''} {ai_result.get('main_idea') or ''} {caption}"
                ).strip()
                if saved_title or saved_body:
                    record_processed_story(
                        title=saved_title,
                        body=saved_body,
                        url=str(video.get("url") or ""),
                        channel_id=target_tiktok_id,
                    )
                if computed_video_sig or dl.get("path"):
                    record_processed_video_vector(
                        computed_video_sig or dl["path"],
                        video_url=str(video.get("url") or ""),
                        channel_id=target_tiktok_id,
                        title=saved_title,
                    )
                from shared.core.production_ledger import record_production_item
                record_production_item(
                    channel_id=target_tiktok_id,
                    source_type=(
                        "telegram"
                        if source.get("is_telegram_bot")
                        else (
                            "vnego"
                            if str(source.get("source_type") or "").strip().lower() == "vnego"
                            else (
                                "facebook_group"
                                if source.get("source_type") == SOURCE_TYPE_GROUP
                                else "facebook_page"
                            )
                        )
                    ),
                    source_name=str(source.get("source_name") or ""),
                    source_url=str(video.get("url") or ""),
                    title_tiktok=str(ai_result.get("title_tiktok") or ""),
                    hook=str(ai_result.get("hook") or ""),
                    script_voice=str(ai_result.get("script_voice") or ""),
                    story_type=str(ai_result.get("story_type") or ""),
                    hook_type=str(ai_result.get("hook_type") or ""),
                    tone=str(ai_result.get("tone") or ""),
                    music_mood=str(ai_result.get("music_mood") or ""),
                    edit_mode="hook_then_original" if hook_then_original else str(edit_mode or ""),
                    have_frame=bool(have_frame or detected_competitor_frame),
                    duration_sec=float(getattr(qa_result, "duration", 0.0) or 0.0),
                    drive_link=str(drive_link or ""),
                    sheet_row=sheet_row,
                    experiment_id=str(ai_result.get("experiment_id") or ""),
                    experiment_variant=str(ai_result.get("experiment_variant") or ""),
                )
            except Exception as vec_err:
                print(f"      ⚠️ Không lưu được Vector chống trùng: {vec_err}")

            print(f"      🎉 XONG!")
            print(f"      📁 Video: {final_path}")
            print(f"      🔗 Link Drive: {drive_link}")
                
            if on_success:
                try:
                    on_success(drive_link, final_path, sheet_row)
                except Exception as e:
                    print(f"      ⚠️ Lỗi callback on_success: {e}")
                
            # Giải phóng bộ nhớ sau khi upload thành công
            print(f"      🧹 Đang dọn dẹp bộ nhớ tạm...")
            try:
                if os.path.exists(work_dir):
                    shutil.rmtree(work_dir)
                if dl and dl.get("path") and os.path.exists(dl["path"]):
                    os.remove(dl["path"])
                print(f"      ✅ Đã giải phóng bộ nhớ cho job {job_id}")
            except Exception as e:
                print(f"      ⚠️ Lỗi khi dọn dẹp: {e}")
                    
            return True

        except Exception as e:
            failure = lifecycle.fail_from_exception(e)
            _append_quality_log(
                "facebook", source.get("source_name", ""), quality_score,
                "failed", stage=failure.stage, item_id=video.get("url", ""),
                error_code=failure.error_code, retryable=failure.retryable,
                message=failure.message,
                qa=qa_result.to_dict() if qa_result else None,
            )
            print(
                f"      ❌ {failure.error_code} ({failure.stage}): "
                f"{failure.message}"
            )
            import traceback
            traceback.print_exc()
            if on_error:
                on_error(
                    f"{failure.error_code} ({failure.stage}): {failure.message}"
                )
            return False

    # ═══════════════════════════════════════════════════
    #  MODE 1: CÓ FRAME
    #  → Giống TikTok: dùng video_remix.create_video_from_source_video
    #  → Intro: hook voice (cột E) + frame + logo + text
    #  → Body:  script voice (cột C) + frame + logo
    # ═══════════════════════════════════════════════════
    def _edit_video_with_frame(self, source_video, hook_voice_path, script_voice_path,
                                title, hook_text, work_dir, job_id, source, tone="Trung tính",
                                music_mood=None, music_energy=2, is_sensitive=False,
                                channel_id=None, beats=None, script_text="",
                                subtitle_style="keyword_highlight",
                                frame_end_sec=None):
        # Ưu tiên đo mốc frame đối thủ chính xác bằng OpenCV (Zero-Shot, bỏ qua logo nhỏ);
        # nếu OpenCV không bắt rõ thì fallback về mốc AI đoán (frame_end_sec).
        cv_detected = False
        try:
            from shared.core.frame_detector import resolve_frame_end_sec

            ai_raw_end = None
            if frame_end_sec not in (None, ""):
                try:
                    ai_raw_end = float(frame_end_sec)
                except (TypeError, ValueError):
                    ai_raw_end = None
            resolved_end, cv_info = resolve_frame_end_sec(
                source_video,
                ai_have_frame=True,
                ai_frame_end_sec=ai_raw_end,
            )
            if cv_info.has_frame and cv_info.confidence >= 0.55:
                cv_detected = True
                print(
                    f"      🎯 OpenCV Frame Detector: {cv_info.reason} "
                    f"| intervals={cv_info.intervals} | conf={cv_info.confidence:.2f}"
                )
                frame_end_sec = resolved_end
        except Exception as cv_err:
            print(f"      ⚠️ OpenCV Frame Detector lỗi ({cv_err}) → dùng mốc AI")

        # Nếu phát hiện frame đối thủ kết thúc giữa video, chuyển sang layout lai:
        # intro có frame thương hiệu + Hook, phần còn lại là video nguồn từ sau mốc cắt.
        if frame_end_sec not in (None, ""):
            try:
                raw_frame_end = float(frame_end_sec)
            except (TypeError, ValueError):
                raw_frame_end = None
            if raw_frame_end is not None and raw_frame_end >= 0:
                source_duration = _get_duration(source_video)
                margin_sec = 0.35 if cv_detected else 1.0
                cut_time = min(source_duration, raw_frame_end + margin_sec)
                src_label = "OpenCV" if cv_detected else "AI"
                print(
                    f"      🧭 Mốc frame đối thủ ({src_label})={raw_frame_end:.3f}s, "
                    f"cắt sau +{margin_sec:.2f}s={cut_time:.3f}s/{source_duration:.3f}s"
                )
                if source_duration > 0 and cut_time >= source_duration * (2 / 3):
                    print("      🖼️ Mốc cắt nằm sau 2/3 video → frame thương hiệu phủ xuyên suốt, giữ video nguồn")
                    return self._edit_video_frame_only(
                        source_video=source_video,
                        hook_voice_path=hook_voice_path,
                        script_voice_path=script_voice_path,
                        title=title,
                        work_dir=work_dir,
                        job_id=job_id,
                        source=source,
                        tone=tone,
                        music_mood=music_mood,
                        music_energy=music_energy,
                        is_sensitive=is_sensitive,
                        channel_id=channel_id,
                    )
                if source_duration > 0 and cut_time < source_duration:
                    same_voice = False
                    try:
                        from shared.core.frame_detector import analyze_audio_continuity

                        audio_info = analyze_audio_continuity(source_video, cut_time)
                        same_voice = audio_info.same_voice
                        print(f"      🎙️ Kiểm tra tông giọng tại {cut_time:.2f}s: {audio_info.reason}")
                    except Exception as aud_err:
                        print(f"      ⚠️ Lỗi phân tích tông giọng ({aud_err}) → mặc định giữ voice gốc sau mốc")

                    if same_voice and script_voice_path and os.path.exists(script_voice_path):
                        print("      🗣️ Cùng 1 thoại xuyên suốt → dùng voice script AI của content cho đoạn sau")
                    else:
                        print("      ✂️ 2 tông giọng khác nhau trước/sau mốc cắt → intro frame + body nguồn giữ nguyên voice gốc")
                        return self._edit_video_no_frame(
                            source_video=source_video,
                            hook_voice_path=hook_voice_path,
                            hook_text=hook_text,
                            title_text=title,
                            intro_overlay_text=title,
                            work_dir=work_dir,
                            job_id=job_id,
                            source=source,
                            tone=tone,
                            music_mood=music_mood,
                            music_energy=music_energy,
                            is_sensitive=is_sensitive,
                            channel_id=channel_id,
                            beats=beats,
                            preserve_full_source_audio=True,
                            title_on_body=False,
                            body_start_sec=cut_time,
                            disable_music=True,
                        )

        # NATIVE FFmpeg implementation cho chế độ CÓ FRAME
        # Sử dụng 1 pass duy nhất: Loop video gốc + chèn full script_voice
        
        final_path = os.path.join(work_dir, f"final_{job_id}.mp4")
        render_error = ""

        def download_asset_safe(folder, filename):
            return _download_asset_safe(folder, filename)

        hook_duration = 5.0
        if hook_voice_path and os.path.exists(hook_voice_path):
            d = _get_duration(hook_voice_path)
            if d > 0:
                hook_duration = d

        is_tele_bot = source.get("is_telegram_bot", False)
        
        raw_title_frame = source.get("title_frame_path")
        title_frame_path = download_asset_safe("frame", raw_title_frame) if is_tele_bot else (raw_title_frame if raw_title_frame else FRAME_PATH)
        if not (title_frame_path and os.path.exists(title_frame_path)):
            _ch_intro = os.path.join(PROJECT_ROOT, "assets", "channels", str(channel_id or "Adsupnews"), "frame_intro.png")
            if os.path.exists(_ch_intro):
                title_frame_path = _ch_intro
            elif os.path.exists(FRAME_PATH):
                title_frame_path = FRAME_PATH
        
        raw_content_frame = source.get("content_frame_path")
        content_frame_path = download_asset_safe("frame", raw_content_frame) if is_tele_bot else (raw_content_frame if raw_content_frame else FRAME_PATH)
        
        raw_logo = source.get("logo_path")
        logo_path = download_asset_safe("logo", raw_logo) if is_tele_bot else (raw_logo if raw_logo else LOGO_PATH)
        
        has_title_frame = bool(title_frame_path and os.path.exists(title_frame_path))
        has_content_frame = bool(content_frame_path and os.path.exists(content_frame_path))
        if str(hook_text or title or "").strip() and not has_title_frame:
            print(f"      ❌ BLOCKED_MISSING_TITLE_FRAME: Thiếu ảnh Frame Title cho kênh '{channel_id}' — từ chối dựng video chỉ có text trơ!")
            return None
        has_logo = False # Tắt lắp logo

        # ── XÂY DỰNG FFMPEG COMMAND (1 PASS) ──
        inputs = []
        input_idx = 0
        
        # Nối audio hook và script TRƯỚC KHI gọi FFmpeg chính (để tránh lỗi -shortest bị treo)
        final_audio_path = None
        if hook_voice_path and os.path.exists(hook_voice_path) and script_voice_path and os.path.exists(script_voice_path):
            final_audio_path = os.path.join(work_dir, f"merged_audio_{job_id}.wav")
            subprocess.run([FFMPEG_BINARY, "-y", "-i", hook_voice_path, "-i", script_voice_path,
                            "-filter_complex", "[0:a][1:a]concat=n=2:v=0:a=1[aout]", 
                            "-map", "[aout]", final_audio_path], capture_output=True)
        elif hook_voice_path and os.path.exists(hook_voice_path):
            final_audio_path = hook_voice_path
        elif script_voice_path and os.path.exists(script_voice_path):
            final_audio_path = script_voice_path

        has_ai_audio = final_audio_path and os.path.exists(final_audio_path)
        
        audio_dur = 0.0
        if has_ai_audio:
            audio_dur = _get_duration(final_audio_path)
        render_duration = audio_dur if audio_dur > 0 else _get_duration(source_video)
        timeline = plan_beat_timeline(
            beats,
            total_duration=max(0.1, render_duration),
            hook_duration=hook_duration,
            media_count=1,
            hook_text=hook_text,
            script_text=script_text,
        )
        target_duration = max(
            0.1,
            render_duration + (0.2 if audio_dur > 0 else 0.0),
        )
        hook_text = resolve_intro_overlay_text(hook_text, timeline)
        print(
            f"      🧭 Beat timeline: {len(timeline.segments)} beats | "
            f"first frame: {hook_text}"
        )
            
        # Dùng -stream_loop -1 để lặp lại video gốc nếu nó ngắn hơn voice
        if has_ai_audio:
            inputs += ["-stream_loop", "-1"]
            
        inputs += ["-i", source_video]
        input_idx += 1
        
        if has_ai_audio:
            inputs += ["-i", final_audio_path]
            main_audio_idx = input_idx
            input_idx += 1
        else:
            main_audio_idx = None
            
        if has_title_frame:
            # Ảnh frame là input tĩnh; loop vô hạn để không làm video kết thúc
            # sớm khi output có thời lượng cố định theo voice.
            inputs += ["-loop", "1", "-i", title_frame_path]
            t_frame_idx = input_idx
            input_idx += 1

        if has_content_frame:
            inputs += ["-loop", "1", "-i", content_frame_path]
            c_frame_idx = input_idx
            input_idx += 1

        if has_logo:
            inputs += ["-loop", "1", "-i", logo_path]
            logo_idx = input_idx
            input_idx += 1

        is_horiz = _is_horizontal(source_video)

        color_grade = resolve_color_grade(
            channel_id or "",
            tone=tone,
            is_sensitive=is_sensitive,
        )
        eq_filter = f",{build_color_filter(color_grade)}"
        print(f"      🎨 Color grade: {color_grade.name}")

        # Auto-detect logo/watermark regions per video
        _logo_regions = _detect_source_logo_regions(source_video, source)
        _bg_init = "[bg_pre]" if _logo_regions else "[bg]"

        if is_horiz:
            filters = [
                "[0:v]scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920,boxblur=10:2[bg_blur]",
                f"[0:v]scale=1080:1920:force_original_aspect_ratio=decrease{eq_filter}[fg]",
                f"[bg_blur][fg]overlay=(W-w)/2:(H-h)/2-150{_bg_init}"
            ]
        else:
            filters = [f"[0:v]scale=1080:1920:force_original_aspect_ratio=decrease,pad=1080:1920:(ow-iw)/2:100{eq_filter}{_bg_init}"]

        if _logo_regions:
            filters.extend(_build_logo_blur_chain("[bg_pre]", _logo_regions))

        current = "[bg]"

        if has_title_frame and has_content_frame:
            filters.append(f"[{t_frame_idx}:v]scale=1080:1920[tf]")
            filters.append(f"[{c_frame_idx}:v]scale=1080:1920[cf]")
            filters.append(f"{current}[tf]overlay=0:0:enable='between(t,0,{hook_duration})'[with_tf]")
            filters.append(f"[with_tf][cf]overlay=0:0:enable='gt(t,{hook_duration})'[with_frame]")
            current = "[with_frame]"
        elif has_title_frame:
            filters.append(f"[{t_frame_idx}:v]scale=1080:1920[tf]")
            filters.append(f"{current}[tf]overlay=0:0[with_frame]")
            current = "[with_frame]"
        elif has_content_frame:
            filters.append(f"[{c_frame_idx}:v]scale=1080:1920[cf]")
            filters.append(f"{current}[cf]overlay=0:0[with_frame]")
            current = "[with_frame]"

        if has_logo:
            filters.append(f"[{logo_idx}:v]scale=1080:1920[logo]")
            filters.append(f"{current}[logo]overlay=0:0[with_logo]")
            current = "[with_logo]"

        raw_font = source.get("font_path")
        font_path = download_asset_safe("font", raw_font) if is_tele_bot else raw_font
        if not font_path or not os.path.exists(font_path):
            font_path = os.path.join(PROJECT_ROOT, "assets", "font", "RobotoCondensed-Bold.ttf")
        has_font = font_path and os.path.exists(font_path)
        # FFmpeg coi "\" là ký tự escape trong filtergraph, nên đường dẫn
        # Windows (D:\...\font.ttf) làm hỏng cả chuỗi filter.
        safe_font_path = str(font_path or "").replace("\\", "/").replace(":", "\\:")

        wrapped_lines = []
        text_cfg = resolve_text_settings(source, channel_id)
        try:
            font_size = int(text_cfg.get("text_size", 65))
        except (TypeError, ValueError):
            font_size = 65
        title_max_width, text_x_val = resolve_title_layout_box(text_cfg)

        if has_font and hook_text:
            safe_text = str(hook_text).replace("'", "").replace(":", "\\:").replace("%", "\\%").strip().upper()
            try:
                text_y1_val = float(text_cfg.get("text_y1", 0) or 0)
                title_y = int(1920 * text_y1_val) if text_y1_val > 0 else 1230
            except (TypeError, ValueError):
                title_y = 1230
            # Vị trí riêng khi video đã chuyển sang frame content. Operator đặt
            # trên Web Hub (text_y_content, tỷ lệ 0-1 theo chiều cao khung);
            # chưa đặt thì mặc định thấp hơn vị trí ở frame title để không đè
            # phần đồ họa của frame.
            try:
                content_ratio = float(text_cfg.get("text_y_content", 0) or 0)
            except (TypeError, ValueError):
                content_ratio = 0.0
            if content_ratio > 0:
                content_y = int(1920 * content_ratio)
            else:
                content_y = min(1920 - 120, title_y + 220)

            manual_position = (
                str(text_cfg.get("text_position_mode", "manual")).lower() == "manual"
            )

            text_color_val = str(text_cfg.get("text_color") or "white").strip() or "white"
            try:
                text_stroke_w = max(0, int(text_cfg.get("text_stroke", 3)))
            except (TypeError, ValueError):
                text_stroke_w = 3
            text_stroke_color = str(text_cfg.get("text_stroke_color") or "black").strip() or "black"
            text_align_val = str(text_cfg.get("text_align") or "left").strip().lower()
            if text_align_val not in {"left", "center", "right"}:
                text_align_val = "left"

            # Title hiển thị xuyên suốt video: giai đoạn frame title dùng
            # title_y, giai đoạn frame content dùng content_y. Cho phép xuống
            # dòng thêm (allow_extra_lines) để câu dài không bị cắt bằng "…".
            title_phases = [
                ("title", title_y, f"between(t,0,{hook_duration:.3f})"),
                ("content", content_y, f"gt(t,{hook_duration:.3f})"),
            ]
            overlay_index = 0
            for phase_name, phase_y, enable_expr in title_phases:
                phase_layout = plan_text_layout(
                    safe_text,
                    font_size=font_size,
                    preferred_x=text_x_val,
                    preferred_y=phase_y,
                    max_width=title_max_width,
                    clamp_to_safe_zone=not manual_position,
                    allow_extra_lines=True,
                )
                for line_index, line in enumerate(phase_layout.lines):
                    line_y = phase_layout.y + line_index * phase_layout.line_spacing
                    if text_align_val == "center":
                        x_expr = f"'{phase_layout.x}+({title_max_width}-text_w)/2'"
                    elif text_align_val == "right":
                        x_expr = f"'{phase_layout.x}+{title_max_width}-text_w'"
                    else:
                        x_expr = str(phase_layout.x)
                    border_part = (
                        f"bordercolor={text_stroke_color}:borderw={text_stroke_w}:"
                        if text_stroke_w > 0
                        else "borderw=0:"
                    )
                    draw_filter = (
                        f"drawtext=fontfile='{safe_font_path}':text='{line}':"
                        f"fontsize={phase_layout.font_size}:fontcolor={text_color_val}:"
                        f"{border_part}"
                        f"shadowcolor=black:shadowx=3:shadowy=3:"
                        f"x={x_expr}:y={line_y}:"
                        f"enable='{enable_expr}'"
                    )
                    label = f"[vtitle_{phase_name}_{line_index}]"
                    filters.append(f"{current}{draw_filter}{label}")
                    current = label
                    overlay_index += 1

        for segment in timeline.segments[1:]:
            beat_text = str(segment.on_screen_text or "").strip()
            if not has_font or not beat_text:
                continue
            safe_beat_text = beat_text.replace("'", "").replace(":", "\\:").replace("%", "\\%")
            beat_layout = plan_text_layout(
                safe_beat_text,
                font_size=48,
                preferred_y=300,
                max_width=840,
            )
            for line_index, line in enumerate(beat_layout.lines):
                output_label = f"[vbeat{segment.index}_{line_index}]"
                line_y = beat_layout.y + line_index * beat_layout.line_spacing
                filters.append(
                    f"{current}drawtext=fontfile='{safe_font_path}':text='{line}':"
                    f"fontsize={beat_layout.font_size}:fontcolor=white:bordercolor=black:borderw=3:"
                    f"x={beat_layout.x}:y={line_y}:"
                    f"enable='between(t,{segment.start:.3f},{segment.end:.3f})'{output_label}"
                )
                current = output_label

        filters.append(f"{current}null[vout]")
        video_map = "[vout]"

        ass_path = None
        if not FACEBOOK_KARAOKE_SUBTITLES_ENABLED:
            print("      🔇 Subtitle karaoke đã tắt cho video nguồn Facebook.")
        if (
            FACEBOOK_KARAOKE_SUBTITLES_ENABLED
            and script_voice_path
            and os.path.exists(script_voice_path)
            and script_text
        ):
            subtitle_preset = get_subtitle_preset(channel_id)
            keywords = [
                value
                for segment in timeline.segments
                for value in segment.must_show
                if value
            ]
            if subtitle_style == "normal":
                keywords = []
            ass_path = os.path.join(work_dir, f"subtitle_{job_id}.ass")
            ass_path = generate_word_ass(
                script_voice_path,
                ass_path,
                time_offset=hook_duration,
                words_per_line=subtitle_preset["max_words"],
                font_size=subtitle_preset["font_size"],
                margin_v=subtitle_preset["margin_v"],
                hex_color=subtitle_preset["hex_color"],
                highlight_color=subtitle_preset["highlight_color"],
                keywords=keywords,
                font_name=subtitle_preset["font_name"],
                margin_l=subtitle_preset["margin_l"],
                margin_r=subtitle_preset["margin_r"],
            )
            if not ass_path:
                ass_path = generate_text_ass(
                    script_text,
                    os.path.join(work_dir, f"subtitle_{job_id}.ass"),
                    duration=_get_duration(script_voice_path),
                    time_offset=hook_duration,
                    words_per_line=subtitle_preset["max_words"],
                    font_size=subtitle_preset["font_size"],
                    margin_v=subtitle_preset["margin_v"],
                    hex_color=subtitle_preset["hex_color"],
                    highlight_color=subtitle_preset["highlight_color"],
                    keywords=keywords,
                    font_name=subtitle_preset["font_name"],
                    margin_l=subtitle_preset["margin_l"],
                    margin_r=subtitle_preset["margin_r"],
                )
        if ass_path and os.path.exists(ass_path):
            safe_ass_path = ass_path.replace("\\", "/").replace(":", "\\:")
            # Phải escape cả dấu hai chấm của ổ đĩa Windows ("D:/..." ->
            # "D\:/..."), nếu không FFmpeg đọc "D" thành tên option.
            fonts_dir = (
                os.path.join(PROJECT_ROOT, "assets", "font")
                .replace("\\", "/")
                .replace(":", "\\:")
            )
            filters.append(
                f"{video_map}subtitles='{safe_ass_path}':fontsdir='{fonts_dir}'[vsub]"
            )
            video_map = "[vsub]"

        # Map audio: chọn đúng một track và duck nhạc khi voice/source audio phát.
        music = select_music(
            music_mood,
            tone=tone,
            energy=music_energy,
            is_sensitive=is_sensitive,
            channel_id=channel_id,
        )
        
        has_audio = False
        try:
            probe = subprocess.run(ffprobe_command("-v", "error", "-select_streams", "a", "-show_entries", "stream=codec_name", "-of", "default=noprint_wrappers=1:nokey=1", source_video), capture_output=True, text=True)
            has_audio = bool(probe.stdout.strip())
        except: pass

        if main_audio_idx is not None:
            main_audio = f"[{main_audio_idx}:a]"
        elif has_audio:
            main_audio = "[0:a]"
        else:
            main_audio = None

        if music:
            inputs += ["-stream_loop", "-1", "-i", music.path]
            bgm_idx = input_idx
            input_idx += 1
            if main_audio:
                mix_duration = audio_dur if audio_dur > 0 else _get_duration(source_video)
                filters.append(
                    build_ducked_mix_filter(
                        main_audio,
                        f"{bgm_idx}:a",
                        mix_duration,
                        music,
                        output_label="aout",
                        label_prefix="facebook_music",
                    )
                )
                audio_map = "[aout]"
            else:
                filters.append(
                    f"[{bgm_idx}:a]atrim=start={music.cue_start_sec:.3f},"
                    f"asetpts=PTS-STARTPTS,"
                    f"loudnorm=I=-14:LRA=9:TP=-1.5[aout]"
                )
                audio_map = "[aout]"
            print(
                f"      🎵 BGM: {os.path.basename(music.path)} | "
                f"mood={music.mood} | energy={music.energy} | bed={music.bed_lufs:.1f} LUFS"
            )
            if music.license_status != "approved":
                print("      ⚠️ BGM chưa có metadata giấy phép approved trong catalog.json")
        else:
            if main_audio:
                filters.append(f"{main_audio}loudnorm=I=-14:LRA=9:TP=-1.5[aout]")
                audio_map = "[aout]"
            else:
                inputs += ["-f", "lavfi", "-i", "anullsrc=channel_layout=stereo:sample_rate=48000"]
                audio_map = f"{input_idx}:a"
                input_idx += 1
            print(f"      ⚠️ Không có BGM phù hợp cho mood={music_mood or tone}; giữ audio chính")

        audio_cues = plan_audio_cues(
            timeline,
            is_sensitive=is_sensitive,
            sfx_dir=os.path.join(PROJECT_ROOT, "assets", "sfx"),
        )
        sfx_labels = []
        for cue_index, cue in enumerate(audio_cues):
            inputs += ["-i", cue.asset_path]
            delay_ms = int(cue.timestamp * 1000)
            label = f"facebook_sfx{cue_index}"
            filters.append(
                f"[{input_idx}:a]adelay={delay_ms}|{delay_ms},"
                f"volume={cue.gain:.2f}[{label}]"
            )
            sfx_labels.append(label)
            input_idx += 1
        if sfx_labels:
            base_audio = audio_map if str(audio_map).startswith("[") else f"[{audio_map}]"
            mixed_input = base_audio + "".join(f"[{label}]" for label in sfx_labels)
            filters.append(
                f"{mixed_input}amix=inputs={1 + len(sfx_labels)}:duration=longest:"
                f"normalize=0,alimiter=limit=0.84[a_final]"
            )
            audio_map = "[a_final]"
            print(f"      🔊 AudioDirector: {len(sfx_labels)} SFX có chủ đích")

        cmd = [FFMPEG_BINARY, "-y"] + inputs
        cmd += ["-filter_complex", ";".join(filters), "-map", video_map]
        cmd += ["-map", f"{audio_map}"]
        
        # Thời lượng đã được xác định từ voice hoặc video nguồn. Không dùng
        # -shortest vì input ảnh/frame là stream tĩnh có thể kết thúc sớm.
        cmd += ["-t", f"{target_duration:.3f}"]
        cmd += [*final_output_args(), final_path]

        print(f"         Tạo video CÓ FRAME (1 pass: Voice full + loop video)...")
        try:
            res = subprocess.run(cmd, capture_output=True, text=True, timeout=300)
            if res.returncode != 0:
                render_error = (res.stderr or "")[-1200:]
                print(f"         ⚠️ FFmpeg lỗi: {res.stderr}")
        except Exception as e:
            render_error = f"{type(e).__name__}: {e}"
            print(f"         ⚠️ FFmpeg lỗi exception: {e}")

        if not os.path.exists(final_path):
            print("         ❌ Không tạo được video chuẩn; không dùng video gốc làm fallback")
            return {
                "final_path": "",
                "watermark_detected": False,
                "error": render_error or "FFmpeg không tạo được file đầu ra.",
            }

        if os.path.exists(final_path):
            size_mb = os.path.getsize(final_path) / 1024 / 1024
            print(f"         ✅ Video CÓ FRAME: {size_mb:.1f}MB")

        watermark_still_present = False
        if _logo_regions:
            from shared.modules.logo_detector import verify_watermark_removed
            watermark_still_present = not verify_watermark_removed(final_path, _logo_regions)
            if watermark_still_present:
                print("         ⚠️ Vẫn phát hiện vùng watermark sau khi blur.")

        return {"final_path": final_path, "watermark_detected": watermark_still_present}

    def _edit_video_frame_only(self, source_video, hook_voice_path, script_voice_path,
                               title, work_dir, job_id, source, tone="Trung tính",
                               music_mood=None, music_energy=2, is_sensitive=False,
                               channel_id=None):
        """Dựng nhánh frame xuyên suốt khi frame đối thủ kéo tới cuối video.

        Frame thương hiệu được phủ lên video nguồn. Trước đây nhánh này chỉ
        mã hóa PNG frame có vùng alpha trong suốt; khi xuất H.264 vùng alpha
        đó biến thành nền trắng và làm người dùng tưởng video bị mất.
        """
        final_path = os.path.join(work_dir, f"final_{job_id}.mp4")
        merged_audio_path = os.path.join(work_dir, f"merged_audio_{job_id}.wav")

        def download_asset_safe(folder, filename):
            if not filename or filename == "-- Trống --":
                return None
            if os.path.isabs(filename):
                return filename if os.path.exists(filename) else None
            local_dir = os.path.join(PROJECT_ROOT, "assets", folder)
            os.makedirs(local_dir, exist_ok=True)
            local_path = os.path.join(local_dir, filename)
            if not os.path.exists(local_path):
                from shared.services.supabase_api import SupabaseAPI
                SupabaseAPI.download_asset("assets", folder, local_dir, filename)
            return local_path if os.path.exists(local_path) else None

        hook_ok = bool(hook_voice_path and os.path.exists(hook_voice_path))
        script_ok = bool(script_voice_path and os.path.exists(script_voice_path))
        if hook_ok and script_ok:
            merge = subprocess.run(
                [
                    FFMPEG_BINARY, "-y", "-i", hook_voice_path, "-i", script_voice_path,
                    "-filter_complex", "[0:a][1:a]concat=n=2:v=0:a=1[aout]",
                    "-map", "[aout]", merged_audio_path,
                ], capture_output=True, text=True,
            )
            audio_path = merged_audio_path if merge.returncode == 0 else hook_voice_path
        elif hook_ok:
            audio_path = hook_voice_path
        elif script_ok:
            audio_path = script_voice_path
        else:
            return {
                "final_path": "",
                "watermark_detected": False,
                "error": "Không có audio Hook/Script cho nhánh frame xuyên suốt.",
            }

        audio_duration = _get_duration(audio_path)
        if audio_duration <= 0:
            return {
                "final_path": "",
                "watermark_detected": False,
                "error": "Không xác định được thời lượng audio cho nhánh frame xuyên suốt.",
            }

        is_tele_bot = source.get("is_telegram_bot", False)
        raw_title_frame = source.get("title_frame_path")
        frame_path = (
            download_asset_safe("frame", raw_title_frame)
            if is_tele_bot
            else (raw_title_frame or FRAME_PATH)
        )
        if not frame_path or not os.path.exists(frame_path):
            return {
                "final_path": "",
                "watermark_detected": False,
                "error": "Không tìm thấy frame thương hiệu cho nhánh frame xuyên suốt.",
            }

        raw_font = source.get("font_path")
        font_path = download_asset_safe("font", raw_font) if is_tele_bot else raw_font
        if not font_path or not os.path.exists(font_path):
            font_path = os.path.join(PROJECT_ROOT, "assets", "font", "RobotoCondensed-Bold.ttf")
        safe_font_path = str(font_path or "").replace("\\", "/").replace(":", "\\:")
        text_cfg = resolve_text_settings(source, channel_id)
        try:
            font_size = int(text_cfg.get("text_size", 65))
        except (TypeError, ValueError):
            font_size = 65
        frame_only_max_w, preferred_x = resolve_title_layout_box(text_cfg)
        try:
            text_y = float(text_cfg.get("text_y1", 0) or 0)
            preferred_y = int(1920 * text_y) if text_y > 0 else 1230
        except (TypeError, ValueError):
            preferred_y = 1230
        text_color = str(text_cfg.get("text_color") or "white").strip() or "white"
        try:
            text_stroke_w = max(0, int(text_cfg.get("text_stroke", 3)))
        except (TypeError, ValueError):
            text_stroke_w = 3
        text_stroke_color = str(text_cfg.get("text_stroke_color") or "black").strip() or "black"
        text_align_val = str(text_cfg.get("text_align") or "center").strip().lower()
        if text_align_val not in {"left", "center", "right"}:
            text_align_val = "center"
        title_value = str(title or "").replace("'", "").replace(":", "\\:").replace("%", "\\%").strip().upper()

        # Giữ video nguồn phía dưới frame. Nếu frame có alpha trong suốt,
        # phần đó sẽ hiển thị video thay vì bị FFmpeg điền trắng khi encode.
        if _is_horizontal(source_video):
            filters = [
                "[0:v]scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920,boxblur=10:2[bg]",
                "[0:v]scale=1080:1920:force_original_aspect_ratio=decrease[fg]",
                "[bg][fg]overlay=(W-w)/2:(H-h)/2[base]",
            ]
        else:
            filters = [
                "[0:v]scale=1080:1920:force_original_aspect_ratio=decrease,pad=1080:1920:(ow-iw)/2:(oh-ih)/2[base]",
            ]
        filters += [
            "[1:v]format=rgba,scale=1080:1920[frame]",
            "[base][frame]overlay=0:0[with_frame]",
        ]
        current = "[with_frame]"
        if safe_font_path and title_value:
            layout = plan_text_layout(
                title_value,
                font_size=font_size,
                preferred_x=preferred_x,
                preferred_y=preferred_y,
                max_width=frame_only_max_w,
                clamp_to_safe_zone=str(text_cfg.get("text_position_mode", "manual")).lower() != "manual",
                allow_extra_lines=True,
            )
            border_part = (
                f"bordercolor={text_stroke_color}:borderw={text_stroke_w}:"
                if text_stroke_w > 0
                else "borderw=0:"
            )
            for index, line in enumerate(layout.lines):
                y_pos = layout.y + index * layout.line_spacing
                if text_align_val == "center":
                    x_expr = f"'{layout.x}+({frame_only_max_w}-text_w)/2'"
                elif text_align_val == "right":
                    x_expr = f"'{layout.x}+{frame_only_max_w}-text_w'"
                else:
                    x_expr = str(layout.x)
                output = f"[vtitle{index}]"
                filters.append(
                    f"{current}drawtext=fontfile='{safe_font_path}':text='{line}':"
                    f"fontsize={layout.font_size}:fontcolor={text_color}:"
                    f"{border_part}shadowcolor=black:shadowx=3:shadowy=3:"
                    f"x={x_expr}:y={y_pos}{output}"
                )
                current = output
        filters.append(f"{current}null[vout]")

        cmd = [
            FFMPEG_BINARY, "-y", "-stream_loop", "-1", "-i", source_video,
            "-loop", "1", "-i", frame_path,
            "-i", audio_path,
            "-filter_complex", ";".join(filters),
            "-map", "[vout]", "-map", "2:a",
            "-t", f"{audio_duration + 0.2:.3f}",
            *final_output_args(), "-shortest", final_path,
        ]
        try:
            result = subprocess.run(cmd, capture_output=True, text=True, timeout=300)
        except Exception as exc:
            return {"final_path": "", "watermark_detected": False, "error": str(exc)}
        if result.returncode != 0 or not os.path.exists(final_path):
            return {
                "final_path": "",
                "watermark_detected": False,
                "error": (result.stderr or "FFmpeg không tạo được frame xuyên suốt.")[-1600:],
            }
        print(f"         ✅ Video FRAME XUYÊN SUỐT: {os.path.getsize(final_path) / 1024 / 1024:.1f}MB")
        return {"final_path": final_path, "watermark_detected": False}

    # ═══════════════════════════════════════════════════
    #  MODE 2: NGUỒN KHÔNG CÓ FRAME
    #  → Đoạn đầu: video gốc (mute) + frame title + hook voice + text hook
    #  → Đoạn sau: video nguồn từ body_start_sec, không frame và không text
    # ═══════════════════════════════════════════════════
    def _edit_video_no_frame(self, source_video, hook_voice_path, hook_text,
                              work_dir, job_id, source, tone="Trung tính",
                              music_mood=None, music_energy=2, is_sensitive=False,
                              channel_id=None, beats=None,
                              preserve_full_source_audio=False,
                              title_on_body=True, title_text="",
                              body_start_sec=0.0, intro_overlay_text="",
                              disable_music=False, body_frame_path="",
                              body_voice_path=""):
        # 3 PASS: Intro (frame + hook/text) -> Body (video gốc từ mốc đã chọn, giữ tiếng gốc hoặc ghép voice script AI) -> Concat
        final_path = os.path.join(work_dir, f"final_{job_id}.mp4")
        temp_intro = os.path.join(work_dir, f"intro_{job_id}.mp4")
        temp_body = os.path.join(work_dir, f"body_{job_id}.mp4")
        render_errors = []

        def download_asset_safe(folder, filename):
            return _download_asset_safe(folder, filename)

        hook_duration = 5.0
        has_hook_voice = hook_voice_path and os.path.exists(hook_voice_path)
        if has_hook_voice:
            d = _get_duration(hook_voice_path)
            if d > 0: hook_duration = d

        has_body_voice = bool(body_voice_path and os.path.exists(body_voice_path))
        body_voice_dur = _get_duration(body_voice_path) if has_body_voice else 0.0
        if has_body_voice and body_voice_dur <= 0:
            has_body_voice = False

        source_duration = _get_duration(source_video)
        try:
            body_start_sec = max(0.0, min(float(body_start_sec or 0.0), source_duration))
        except (TypeError, ValueError):
            body_start_sec = 0.0
        remaining_source_duration = max(0.1, source_duration - body_start_sec)
        if has_body_voice:
            body_duration = max(0.5, body_voice_dur + 0.25)
        else:
            body_duration = (
                remaining_source_duration
                if preserve_full_source_audio
                else min(
                    remaining_source_duration,
                    max(0.1, TARGET_VIDEO_DURATION_SECONDS - hook_duration),
                )
            )
        spoken_hook_text = str(hook_text or "").strip()
        title_text = str(title_text or "").strip() or spoken_hook_text
        timeline = plan_beat_timeline(
            beats,
            total_duration=max(0.1, hook_duration + body_duration),
            hook_duration=hook_duration,
            media_count=1,
            hook_text=spoken_hook_text,
        )
        spoken_hook_text = resolve_intro_overlay_text(spoken_hook_text, timeline)
        intro_text = (
            str(intro_overlay_text or "").strip()
            or spoken_hook_text
            or title_text
        )
        print(
            f"      🧭 Intro theo thoại Hook: {spoken_hook_text} | "
            f"Text intro: {intro_text}"
        )

        is_tele_bot = source.get("is_telegram_bot", False)
        
        raw_logo = source.get("logo_path")
        logo_path = download_asset_safe("logo", raw_logo) if is_tele_bot else (raw_logo if raw_logo else LOGO_PATH)
        
        # Nguồn không có frame chỉ nghĩa là video gốc không mang sẵn
        # template. Intro vẫn dùng frame title của kênh; body không chèn
        # frame. Ưu tiên frame theo nguồn, rồi fallback frame Facebook.
        raw_title_frame = source.get("title_frame_path")
        title_frame_path = (
            download_asset_safe("frame", raw_title_frame)
            if is_tele_bot
            else (raw_title_frame or FRAME_PATH)
        )
        if not (title_frame_path and os.path.exists(title_frame_path)):
            _ch_intro = os.path.join(PROJECT_ROOT, "assets", "channels", str(channel_id or "Adsupnews"), "frame_intro.png")
            if os.path.exists(_ch_intro):
                title_frame_path = _ch_intro
            elif os.path.exists(FRAME_PATH):
                title_frame_path = FRAME_PATH
        has_intro_frame = bool(title_frame_path and os.path.exists(title_frame_path))
        if str(intro_text or title_text or "").strip() and not has_intro_frame:
            print(f"      ❌ BLOCKED_MISSING_TITLE_FRAME: Thiếu ảnh Frame Intro cho kênh '{channel_id}' — từ chối dựng video chỉ có text trơ!")
            return None
        has_logo = False # Tắt lắp logo
        is_horiz = _is_horizontal(source_video)

        color_grade = resolve_color_grade(
            channel_id or "",
            tone=tone,
            is_sensitive=is_sensitive,
        )
        eq_filter = f",{build_color_filter(color_grade)}"
        print(f"      🎨 Color grade: {color_grade.name}")

        # Auto-detect logo/watermark regions (run once, used for both intro & body)
        _logo_regions = _detect_source_logo_regions(source_video, source)
        _bg_init = "[bg_pre]" if _logo_regions else "[bg]"

        # Cài đặt chung FFmpeg để đảm bảo đồng bộ khi concat
        COMMON_OUTPUT = final_output_args()

        # Kiểm tra video gốc có audio không
        has_audio = False
        try:
            probe = subprocess.run(ffprobe_command("-v", "error", "-select_streams", "a", "-show_entries", "stream=codec_name", "-of", "default=noprint_wrappers=1:nokey=1", source_video), capture_output=True, text=True)
            has_audio = bool(probe.stdout.strip())
        except: pass

        music = None if disable_music else select_music(
            music_mood,
            tone=tone,
            energy=music_energy,
            is_sensitive=is_sensitive,
            channel_id=channel_id,
        )
        if music:
            print(
                f"      🎵 BGM hook: {os.path.basename(music.path)} | "
                f"mood={music.mood} | energy={music.energy} | bed={music.bed_lufs:.1f} LUFS"
            )
            if music.license_status != "approved":
                print("      ⚠️ BGM chưa có metadata giấy phép approved trong catalog.json")
        else:
            print(f"      ⚠️ Không có BGM phù hợp cho mood={music_mood or tone}; giữ audio chính")

        print(f"         Tạo video KHÔNG FRAME - Bước 1: Dựng Intro (Độ dài: {hook_duration}s)...")
        # 1. DỰNG INTRO (Dùng đoạn đầu của video, cắt đúng hook_duration)
        intro_inputs = ["-stream_loop", "-1", "-i", source_video]
        if has_hook_voice: intro_inputs += ["-i", hook_voice_path]
        else: intro_inputs += ["-f", "lavfi", "-i", "anullsrc=channel_layout=stereo:sample_rate=48000"]
        if has_intro_frame: intro_inputs += ["-i", title_frame_path]
        if has_logo: intro_inputs += ["-i", logo_path]
        intro_bgm_idx = 2 + int(has_intro_frame) + int(bool(has_logo))
        if music: intro_inputs += ["-stream_loop", "-1", "-i", music.path]

        intro_filters = []
        if is_horiz:
            intro_filters.extend([
                "[0:v]scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920,boxblur=10:2[bg_blur]",
                f"[0:v]scale=1080:1920:force_original_aspect_ratio=decrease{eq_filter}[fg]",
                f"[bg_blur][fg]overlay=(W-w)/2:(H-h)/2-150{_bg_init}"
            ])
        else:
            intro_filters.append(f"[0:v]scale=1080:1920:force_original_aspect_ratio=decrease,pad=1080:1920:(ow-iw)/2:100{eq_filter}{_bg_init}")
        if _logo_regions:
            intro_filters.extend(_build_logo_blur_chain("[bg_pre]", _logo_regions))
        curr_intro = "[bg]"
        in_idx = 2
        
        if has_intro_frame:
            intro_filters.append(f"[{in_idx}:v]scale=1080:1920[frame];{curr_intro}[frame]overlay=0:0[v_f]")
            curr_intro = "[v_f]"
            in_idx += 1
            
        if has_logo:
            intro_filters.append(f"[{in_idx}:v]scale=1080:1920[logo];{curr_intro}[logo]overlay=0:0[v_l]")
            curr_intro = "[v_l]"
            
        raw_font = source.get("font_path")
        font_path = download_asset_safe("font", raw_font) if is_tele_bot else raw_font
        if not font_path or not os.path.exists(font_path):
            font_path = os.path.join(PROJECT_ROOT, "assets", "font", "RobotoCondensed-Bold.ttf")
        has_font = font_path and os.path.exists(font_path)
        # FFmpeg coi "\" là ký tự escape trong filtergraph, nên đường dẫn
        # Windows (D:\...\font.ttf) làm hỏng cả chuỗi filter.
        safe_font_path = str(font_path or "").replace("\\", "/").replace(":", "\\:")

        # Text chỉ hiển thị ở intro; body không lặp lại hook/title.
        title_overlay_text = ""
        title_font_size = 65
        title_x = 65
        title_intro_y = 1230
        title_body_y = 1230
        text_cfg = resolve_text_settings(source, channel_id)
        title_manual_position = (
            str(text_cfg.get("text_position_mode", "manual")).lower() == "manual"
        )
        title_color = str(text_cfg.get("text_color") or "white").strip() or "white"
        if has_font and intro_text:
            title_overlay_text = (
                str(intro_text).replace("'", "").replace(":", "\\:").replace("%", "\\%").strip().upper()
            )
            try:
                title_font_size = int(text_cfg.get("text_size", 65))
            except (TypeError, ValueError):
                title_font_size = 65
            try:
                title_x = int(text_cfg.get("text_x", 65))
            except (TypeError, ValueError):
                title_x = 65
            try:
                text_y1_val = float(text_cfg.get("text_y1", 0) or 0)
                title_intro_y = int(1920 * text_y1_val) if text_y1_val > 0 else 1230
            except (TypeError, ValueError):
                title_intro_y = 1230
            try:
                content_ratio = float(text_cfg.get("text_y_content", 0) or 0)
            except (TypeError, ValueError):
                content_ratio = 0.0
            title_body_y = (
                int(1920 * content_ratio) if content_ratio > 0
                else min(1920 - 120, title_intro_y + 220)
            )

        if title_overlay_text:
            try:
                no_frame_stroke_w = max(0, int(text_cfg.get("text_stroke", 3)))
            except (TypeError, ValueError):
                no_frame_stroke_w = 3
            no_frame_stroke_color = str(text_cfg.get("text_stroke_color") or "black").strip() or "black"
            no_frame_align = str(text_cfg.get("text_align") or "center").strip().lower()
            if no_frame_align not in {"left", "center", "right"}:
                no_frame_align = "center"
            no_frame_max_w, title_x = resolve_title_layout_box(text_cfg)

            # allow_extra_lines: câu dài tự xuống dòng thêm thay vì bị cắt "…".
            layout = plan_text_layout(
                title_overlay_text,
                font_size=title_font_size,
                preferred_x=title_x,
                preferred_y=title_intro_y,
                max_width=no_frame_max_w,
                clamp_to_safe_zone=not title_manual_position,
                allow_extra_lines=True,
            )

            border_part = (
                f"bordercolor={no_frame_stroke_color}:borderw={no_frame_stroke_w}:"
                if no_frame_stroke_w > 0
                else "borderw=0:"
            )
            for i, line in enumerate(layout.lines):
                y_pos = layout.y + (i * layout.line_spacing)
                if no_frame_align == "center":
                    x_expr = f"'{layout.x}+({no_frame_max_w}-text_w)/2'"
                elif no_frame_align == "right":
                    x_expr = f"'{layout.x}+{no_frame_max_w}-text_w'"
                else:
                    x_expr = str(layout.x)
                draw_filter = f"drawtext=fontfile='{safe_font_path}':text='{line}':fontsize={layout.font_size}:fontcolor={title_color}:{border_part}shadowcolor=black:shadowx=3:shadowy=3:x={x_expr}:y={y_pos}"
                intro_filters.append(f"{curr_intro}{draw_filter}[vt{i}]")
                curr_intro = f"[vt{i}]"

        intro_filters.append(f"{curr_intro}null[vout]")
        if music:
            intro_filters.append(
                build_ducked_mix_filter(
                    "1:a",
                    f"{intro_bgm_idx}:a",
                    hook_duration,
                    music,
                    output_label="aout",
                    label_prefix="facebook_intro_music",
                )
            )
        else:
            if disable_music:
                # Nhánh frame-transition chỉ yêu cầu Hook nguyên bản; tránh
                # loudnorm để không tạo latency khiến đoạn intro bị kéo dài.
                intro_filters.append(
                    "[1:a]aformat=sample_rates=48000:channel_layouts=stereo[aout]"
                )
            else:
                intro_filters.append("[1:a]loudnorm=I=-14:LRA=9:TP=-1.5[aout]")

        # Audio filters (đặc biệt loudnorm/sidechaincompress) có một lượng
        # latency nhỏ; nếu cắt đúng bằng duration Hook, MP4 trung gian có thể
        # bị mux chỉ còn video vì audio chưa kịp phát frame đầu tiên. Chừa
        # đệm ngắn rồi concat sẽ giữ đủ tiếng Hook.
        intro_mux_duration = hook_duration if disable_music else hook_duration + 0.25
        cmd_intro = [FFMPEG_BINARY, "-y"] + intro_inputs + ["-filter_complex", ";".join(intro_filters), "-map", "[vout]", "-map", "[aout]", "-t", str(intro_mux_duration)] + COMMON_OUTPUT + [temp_intro]
        try:
            subprocess.run(cmd_intro, check=True, capture_output=True, text=True)
        except subprocess.CalledProcessError as e:
            detail = (e.stderr or "")[-1200:]
            render_errors.append(f"intro: {detail}")
            print(f"❌ Lỗi render Intro: {detail}")

        print(
            "         Tạo video KHÔNG FRAME - Bước 2: Dựng Body "
            f"({body_duration:.1f}s từ {body_start_sec:.3f}s; "
            + (
                "video gốc sạch + ghép Voice Script AI)..."
                if has_body_voice
                else (
                    "giữ trọn video và âm thanh nguồn)..."
                    if preserve_full_source_audio
                    else f"tổng mục tiêu khoảng {TARGET_VIDEO_DURATION_SECONDS}s)..."
                )
            )
        )
        # 2. DỰNG BODY (từ mốc đã xác định, center, không frame/text)
        body_inputs = []
        if has_body_voice:
            body_inputs += ["-stream_loop", "-1"]
        if body_start_sec > 0.001:
            body_inputs += ["-ss", f"{body_start_sec:.3f}"]
        body_inputs += ["-i", source_video]
        src_dur = body_duration
        next_idx = 1
        if has_body_voice:
            body_inputs += ["-i", body_voice_path]
            body_audio_idx = next_idx
            next_idx += 1
        elif not has_audio:
            d_str = f":d={src_dur}" if src_dur > 0 else ""
            body_inputs += ["-f", "lavfi", "-i", f"anullsrc=channel_layout=stereo:sample_rate=48000{d_str}"]
            body_audio_idx = next_idx
            next_idx += 1
        else:
            body_audio_idx = 0

        logo_idx = None
        if has_logo:
            body_inputs += ["-i", logo_path]
            logo_idx = next_idx
            next_idx += 1

        use_body_bgm = bool(music and (has_body_voice or not has_audio))
        body_bgm_idx = None
        if use_body_bgm:
            body_inputs += ["-stream_loop", "-1", "-i", music.path]
            body_bgm_idx = next_idx
            next_idx += 1

        has_body_frame = bool(body_frame_path and os.path.exists(body_frame_path))
        body_frame_idx = None
        if has_body_frame:
            body_inputs += ["-i", body_frame_path]
            body_frame_idx = next_idx
            next_idx += 1

        body_filters = []
        if is_horiz:
            body_filters.extend([
                "[0:v]scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920,boxblur=10:2[bg_blur]",
                f"[0:v]scale=1080:1920:force_original_aspect_ratio=decrease{eq_filter}[fg]",
                f"[bg_blur][fg]overlay=(W-w)/2:(H-h)/2{_bg_init}"
            ])
        else:
            body_filters.append(f"[0:v]scale=1080:1920:force_original_aspect_ratio=decrease,pad=1080:1920:(ow-iw)/2:(oh-ih)/2{eq_filter}{_bg_init}")
        if _logo_regions:
            body_filters.extend(_build_logo_blur_chain("[bg_pre]", _logo_regions))
        curr_body = "[bg]"

        if has_body_frame and body_frame_idx is not None:
            body_filters.append(f"[{body_frame_idx}:v]scale=1080:1920[frame_b];{curr_body}[frame_b]overlay=0:0[v_bfr]")
            curr_body = "[v_bfr]"

        if has_logo and logo_idx is not None:
            body_filters.append(f"[{logo_idx}:v]scale=1080:1920[logo];{curr_body}[logo]overlay=0:0[v_l]")
            curr_body = "[v_l]"

        # Bất cứ khi nào Body có phủ Frame thương hiệu (has_body_frame) hoặc title_on_body=True,
        # luôn vẽ đủ chữ tiêu đề theo đúng căn lề/khung của kênh để không bao giờ bị frame rỗng không chữ.
        if title_overlay_text and (title_on_body or has_body_frame):
            body_title_layout = plan_text_layout(
                title_overlay_text,
                font_size=title_font_size,
                preferred_x=title_x,
                preferred_y=title_body_y,
                max_width=no_frame_max_w,
                clamp_to_safe_zone=not title_manual_position,
                allow_extra_lines=True,
            )
            for line_index, line in enumerate(body_title_layout.lines):
                line_y = body_title_layout.y + line_index * body_title_layout.line_spacing
                if no_frame_align == "center":
                    x_expr = f"'{body_title_layout.x}+({no_frame_max_w}-text_w)/2'"
                elif no_frame_align == "right":
                    x_expr = f"'{body_title_layout.x}+{no_frame_max_w}-text_w'"
                else:
                    x_expr = str(body_title_layout.x)
                body_filters.append(
                    f"{curr_body}drawtext=fontfile='{safe_font_path}':text='{line}':"
                    f"fontsize={body_title_layout.font_size}:fontcolor={title_color}:"
                    f"{border_part}shadowcolor=black:shadowx=3:shadowy=3:"
                    f"x={x_expr}:y={line_y}[vbtitle{line_index}]"
                )
                curr_body = f"[vbtitle{line_index}]"

        body_filters.append(f"{curr_body}null[vout]")
        
        audio_map = f"{body_audio_idx}:a"
        if use_body_bgm and body_bgm_idx is not None:
            body_filters.append(
                build_ducked_mix_filter(
                    audio_map,
                    f"{body_bgm_idx}:a",
                    src_dur,
                    music,
                    output_label="aout",
                    label_prefix="facebook_body_music",
                    music_offset_sec=hook_duration,
                )
            )
        else:
            body_filters.append(f"[{audio_map}]loudnorm=I=-14:LRA=9:TP=-1.5[aout]")
        audio_map = "[aout]"
        
        extra_tail = [] if has_body_voice else ["-shortest"]
        cmd_body = [FFMPEG_BINARY, "-y"] + body_inputs + ["-filter_complex", ";".join(body_filters), "-map", "[vout]", "-map", audio_map, "-t", f"{body_duration:.3f}"] + COMMON_OUTPUT + extra_tail + [temp_body]
        
        try:
            subprocess.run(cmd_body, check=True, capture_output=True, text=True)
        except subprocess.CalledProcessError as e:
            detail = (e.stderr or "")[-1200:]
            render_errors.append(f"body: {detail}")
            print(f"❌ Lỗi render Body: {detail}")

        print(f"         Tạo video KHÔNG FRAME - Bước 3: Ghép nối (Concat)...")
        # 3. CONCAT
        # Không dùng concat demuxer + stream copy ở đây. Demuxer lấy cấu trúc
        # stream của file đầu tiên làm khuôn; nếu Intro/Body có khác biệt nhỏ
        # về audio (sample rate, channel layout hoặc timestamp), nó có thể
        # xuất MP4 chỉ còn video dù cả hai file trung gian đều có tiếng.
        # Concat filter ép chuẩn audio trước khi nối và luôn map cả video lẫn
        # audio ở file cuối.
        concat_files = [path for path in (temp_intro, temp_body) if os.path.exists(path)]
        if len(concat_files) == 2:
            concat_filter = (
                "[0:v:0]setpts=PTS-STARTPTS[v0];"
                "[0:a:0]aresample=48000,aformat=sample_rates=48000:"
                "channel_layouts=stereo[a0];"
                "[1:v:0]setpts=PTS-STARTPTS[v1];"
                "[1:a:0]aresample=48000,aformat=sample_rates=48000:"
                "channel_layouts=stereo[a1];"
                "[v0][a0][v1][a1]concat=n=2:v=1:a=1[vcat][acat]"
            )
            cmd_concat = [
                FFMPEG_BINARY, "-y",
                "-i", concat_files[0],
                "-i", concat_files[1],
                "-filter_complex", concat_filter,
                "-map", "[vcat]", "-map", "[acat]",
                *COMMON_OUTPUT,
                final_path,
            ]
        elif len(concat_files) == 1:
            # Giữ fallback cho trường hợp một pass trung gian thất bại; vẫn
            # re-encode và map audio rõ ràng để không tạo file câm.
            cmd_concat = [
                FFMPEG_BINARY, "-y", "-i", concat_files[0],
                "-map", "0:v:0", "-map", "0:a:0?",
                *COMMON_OUTPUT,
                final_path,
            ]
        else:
            cmd_concat = []
        try:
            if not cmd_concat:
                raise subprocess.CalledProcessError(1, [FFMPEG_BINARY])
            subprocess.run(cmd_concat, check=True, capture_output=True, text=True)
        except subprocess.CalledProcessError as e:
            detail = (e.stderr or "")[-1200:]
            render_errors.append(f"concat: {detail}")
            print(f"❌ Lỗi Concat: {detail}")
        
        try:
            os.remove(temp_intro)
            os.remove(temp_body)
        except OSError:
            pass
        
        if not os.path.exists(final_path):
            print("         ❌ Không tạo được video chuẩn; không dùng video gốc làm fallback")
            return {
                "final_path": "",
                "watermark_detected": False,
                "error": " | ".join(render_errors)
                or "FFmpeg không tạo được file đầu ra.",
            }

        if os.path.exists(final_path):
            size_mb = os.path.getsize(final_path) / 1024 / 1024
            print(f"         ✅ Video NO FRAME: {size_mb:.1f}MB")

        watermark_still_present = False
        if _logo_regions:
            from shared.modules.logo_detector import verify_watermark_removed
            still_present = not verify_watermark_removed(final_path, _logo_regions)
            if still_present:
                print("         ⚠️ Vẫn phát hiện vùng watermark sau khi blur (đã xử lý blur).")

        return {"final_path": final_path, "watermark_detected": False}

    # ═══════════════════════════════════════════════════
    #  SUPABASE HELPERS
    # ═══════════════════════════════════════════════════
    def _get_active_sources(self) -> list:
        all_sources = load_active_sources(supabase, self.source_scope)
        if not self.channels:
            return all_sources
        allowed = {ch.lower() for ch in self.channels}
        return [
            src
            for src in all_sources
            if _get_source_target_channel(src).lower() in allowed
        ]

    def _update_scan_time(self, source: dict, last_video_id: str = None):
        try:
            update_scan_checkpoint(supabase, source, last_video_id)
        except Exception as error:
            print(f"      ⚠️ Không cập nhật được checkpoint: {error}")

    def _insert_video_record(
        self,
        source: dict,
        video: dict,
        dl: dict,
        ai_result: dict,
        final_path: str,
    ) -> str | None:
        try:
            return insert_video_record(
                supabase, source, video, dl, ai_result, final_path
            )
        except Exception as e:
            if "23505" in str(e):
                return None
            print(f"      ⚠️ DB insert lỗi: {e}")
            return None

    def _claim_video_record(self, source: dict, video: dict) -> str | None:
        return claim_video_record(supabase, source, video)

    def _finalize_video_record(
        self,
        source: dict,
        record_id: str,
        dl: dict,
        ai_result: dict,
        final_path: str,
        *,
        drive_link: str | None = None,
        sheet_row: int | None = None,
    ) -> None:
        finalize_video_record(
            supabase,
            source,
            record_id,
            dl,
            ai_result,
            final_path,
            drive_link=drive_link,
            sheet_row=sheet_row,
        )

    def _check_hash_exists(self, file_hash: str, source: dict) -> bool:
        try:
            return file_hash_exists(supabase, source, file_hash)
        except Exception as error:
            print(f"      ❌ Không xác minh được hash với Supabase: {error}")
            raise RuntimeError(
                "Không thể kiểm tra video trùng; đã dừng để tránh tạo bản sao."
            ) from error

    def _check_video_id_exists(self, source: dict, video_id: str) -> bool:
        try:
            return video_id_exists(supabase, source, video_id)
        except Exception as error:
            print(f"      ❌ Không xác minh được Facebook video ID với Supabase: {error}")
            raise RuntimeError(
                "Không thể kiểm tra video trùng; đã dừng để tránh tạo bản sao."
            ) from error


# ═══════════════════════════════════════════════════
#  ENTRY POINT
# ═══════════════════════════════════════════════════
def main():
    import argparse
    parser = argparse.ArgumentParser(description="Facebook News Auto Remix Pipeline")
    parser.add_argument("command", nargs="?", default="run-once",
                       choices=["run-once", "start", "login"],
                       help="run-once: chạy 1 lần | start: chạy liên tục | login: login Facebook")
    parser.add_argument("--interval", type=int, default=30,
                       help="Khoảng cách giữa các lần quét (phút)")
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

    selected_channels = [
        ch.strip()
        for ch in str(args.channels or "").split(",")
        if ch.strip()
    ]
    pipeline = FBNewsPipeline(
        source_scope=args.source_scope,
        channels=selected_channels,
    )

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
