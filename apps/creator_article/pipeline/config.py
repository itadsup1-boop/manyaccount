"""Configuration, Supabase client, tracing, production job snapshot, and temp cleanup for Article pipeline."""

from __future__ import annotations

import os
import shutil
import sys
from pathlib import Path

PROJECT_ROOT = str(Path(__file__).resolve().parents[3])
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)
CREATOR_ARTICLE_DIR = str(Path(__file__).resolve().parents[1])
if CREATOR_ARTICLE_DIR not in sys.path:
    sys.path.insert(0, CREATOR_ARTICLE_DIR)

from shared.core.quality_log import append_pipeline_event, append_quality_event  # noqa: E402

ENV_FILE = os.path.join(PROJECT_ROOT, ".env")


def load_env() -> dict[str, str]:
    env: dict[str, str] = {}
    if os.path.exists(ENV_FILE):
        with open(ENV_FILE, "r", encoding="utf-8", errors="replace") as fh:
            for line in fh:
                line = line.strip()
                if line and not line.startswith("#") and "=" in line:
                    key, val = line.split("=", 1)
                    env[key.strip()] = val.strip()
                    if val.strip():
                        os.environ.setdefault(key.strip(), val.strip())
    return env


ENV = load_env()
SUPABASE_URL = ENV.get("SUPABASE_URL", "")
SUPABASE_KEY = ENV.get("SUPABASE_KEY", "")
VOICE_PROFILE_ID = ENV.get("VOICEBOX_PROFILE_ID", "3fb3db24-b0af-4db4-b75f-b897f0431843")

try:
    ARTICLE_DELAY_SECONDS = max(0, int(ENV.get("ARTICLE_DELAY_SECONDS", "0")))
except (TypeError, ValueError):
    ARTICLE_DELAY_SECONDS = 0

try:
    ARTICLE_SUCCESS_BATCH_SIZE = max(1, int(ENV.get("ARTICLE_SUCCESS_BATCH_SIZE", "5")))
except (TypeError, ValueError):
    ARTICLE_SUCCESS_BATCH_SIZE = 5

try:
    from supabase import create_client

    if SUPABASE_URL and SUPABASE_KEY and not SUPABASE_KEY.startswith("your_"):
        supabase_client = create_client(SUPABASE_URL, SUPABASE_KEY)
    else:
        from shared.services.supabase_api import supabase as supabase_client
except Exception as exc:
    print(f"❌ Lỗi Supabase: {exc}")
    sys.exit(1)

QUALITY_LOG_PATH = os.path.join(PROJECT_ROOT, "data", "quality_log.jsonl")


def trace_pipeline_step(
    channel_id: str,
    article_url: str,
    stage: str,
    event: str,
    *,
    normalize_url_fn=None,
    message: str = "",
    error_code: str = "",
    retryable: bool | None = None,
    metadata: dict | None = None,
) -> None:
    """Print and persist one human-readable pipeline checkpoint."""
    try:
        append_pipeline_event(
            "article",
            article_url,
            stage,
            event,
            channel_id=channel_id,
            message=message,
            error_code=error_code,
            retryable=retryable,
            metadata=metadata,
        )
    except Exception:
        pass
    norm_url = normalize_url_fn(article_url) if normalize_url_fn else str(article_url or "").strip()
    suffix = f" — {message}" if message else ""
    print(
        f"[TRACE][{channel_id}] {event.upper()} stage={stage} url={norm_url}{suffix}",
        flush=True,
    )


def append_article_quality_log(
    pipeline: str,
    source_name: str,
    quality_score: int,
    status: str,
    reason: str = "",
    **metadata,
) -> None:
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


def save_production_job_snapshot(
    id_tiktok: str,
    article_url: str,
    ai_result: dict,
    editorial_profile: dict,
):
    """Lưu JSON kịch bản khoá vào job store để luồng dựng video mới dùng."""
    try:
        from adsup_central_hub.backend.services.production_jobs import save_job
        from shared.core.locked_script import build_storyboard, validate_locked_script

        channel = str(id_tiktok or "").replace("@", "").strip()
        report = validate_locked_script(ai_result, profile=editorial_profile, channel_id=channel)
        storyboard = build_storyboard(ai_result, report=report)
        status = "imported" if report.passed else "blocked"
        job_id, created = save_job(
            ai_result,
            channel_id=channel,
            validation=report.to_dict(),
            storyboard=storyboard,
            status=status,
            source_url=article_url,
        )
        state = "mới" if created else "đã tồn tại"
        print(
            f"   [KÊNH {id_tiktok}] 🗂️ Production job {job_id} ({state}), "
            f"status={status}, beats={report.beat_count}, "
            f"duration_hint={report.total_hint_seconds:.1f}s"
        )
        if not report.passed:
            for issue in report.errors:
                print(f"      ⛔ {issue.code}: {issue.message}")
        return job_id, report
    except Exception as exc:
        print(f"   [KÊNH {id_tiktok}] ⚠️ Không lưu được production job: {exc}")
        return None, None


def cleanup_job(job_dir: str) -> None:
    if not os.path.exists(job_dir):
        return
    try:
        total_size = 0
        for dirpath, _dirnames, filenames in os.walk(job_dir):
            for fname in filenames:
                total_size += os.path.getsize(os.path.join(dirpath, fname))
        size_mb = total_size / (1024 * 1024)
        shutil.rmtree(job_dir)
        print(f"   🧹 Dọn {size_mb:.1f} MB tạm của {os.path.basename(job_dir)}")
    except Exception:
        pass


def cleanup_old_jobs(temp_dir: str) -> None:
    if not os.path.exists(temp_dir):
        return
    old_jobs = [
        d for d in os.listdir(temp_dir)
        if os.path.isdir(os.path.join(temp_dir, d)) and d.startswith("article_")
    ]
    total_freed = 0
    for job_name in old_jobs:
        job_path = os.path.join(temp_dir, job_name)
        try:
            for dirpath, _dirnames, filenames in os.walk(job_path):
                for fname in filenames:
                    total_freed += os.path.getsize(os.path.join(dirpath, fname))
            shutil.rmtree(job_path)
        except Exception:
            pass
    if total_freed > 0:
        print(f"🧹 Đã dọn dẹp {len(old_jobs)} job cũ, giải phóng {total_freed / (1024 * 1024):.1f} MB")
