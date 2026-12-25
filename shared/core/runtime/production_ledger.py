"""Sổ cái sản xuất thống nhất (Unified Production Ledger) cho mọi nguồn nội dung.

Ghi nhận đầy đủ metadata kịch bản/nguồn/chế độ dựng mỗi khi 1 video hoàn thành
(Bài Báo, Facebook Page, Facebook Group, TikTok Matrix, Telegram Bot) để khớp
ngược với số liệu hiệu suất từ TikTok Analytics Dashboard (`http://127.0.0.1:4000`).
"""

from __future__ import annotations

import json
import os
import re
import threading
import unicodedata
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Mapping


PROJECT_ROOT = Path(__file__).resolve().parents[3]
DEFAULT_LEDGER_PATH = PROJECT_ROOT / "data" / "production_ledger.jsonl"
_LOCK = threading.RLock()


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _clean_channel_id(value: Any) -> str:
    return str(value or "").replace("@", "").strip()


def normalize_match_text(text: Any) -> str:
    raw = str(text or "").lower().replace("đ", "d")
    raw = unicodedata.normalize("NFD", raw)
    raw = "".join(ch for ch in raw if unicodedata.category(ch) != "Mn")
    raw = re.sub(r"#\S+|https?://\S+", " ", raw)
    raw = re.sub(r"[^a-z0-9\s]+", " ", raw)
    return re.sub(r"\s+", " ", raw).strip()


def _word_count(text: Any) -> int:
    return len(re.findall(r"[0-9A-Za-zÀ-ỹĐđ]+", str(text or "")))


def _resolve_active_prompt_state(channel_id: str, data_dir: Path) -> tuple[int, int, bool]:
    """Resolve active Hermes playbook_version, prompt_directive_version, and enabled state."""
    clean_norm = _clean_channel_id(channel_id).lower()
    if not clean_norm:
        return 0, 0, False

    pb_version = 0
    pb_enabled = False
    pb_path = data_dir / "ai_learning_playbooks.json"
    if pb_path.is_file():
        try:
            raw = json.loads(pb_path.read_text(encoding="utf-8", errors="ignore"))
            if isinstance(raw, Mapping):
                for key, st in raw.items():
                    if not isinstance(st, Mapping):
                        continue
                    st_norm = _clean_channel_id(st.get("channel_id") or key).lower()
                    if st_norm == clean_norm:
                        pb_version = int(st.get("active_version") or 0)
                        pb_enabled = bool(st.get("enabled", False)) and bool(st.get("active_playbook"))
                        break
        except Exception:
            pass

    dir_version = 0
    dir_path = data_dir / "ai_prompt_directives.json"
    if dir_path.is_file():
        try:
            raw_d = json.loads(dir_path.read_text(encoding="utf-8", errors="ignore"))
            if isinstance(raw_d, Mapping):
                for key, st in raw_d.items():
                    if not isinstance(st, Mapping):
                        continue
                    st_norm = _clean_channel_id(st.get("channel_id") or key).lower()
                    if st_norm == clean_norm:
                        if str(st.get("active_directive") or "").strip():
                            dir_version = int(st.get("active_version") or 0)
                        break
        except Exception:
            pass

    return pb_version, dir_version, pb_enabled


_TOPIC_CLUSTER_RULES: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("finance_economy", ("giá vàng", "chứng khoán", "lãi suất", "ngân hàng", "tỷ giá", "lạm phát", "bất động sản", "thuế", "gdp", "cổ phiếu", "bitcoin", "tài chính")),
    ("automotive", ("ô tô", "xe điện", "vinfast", "toyota", "honda", "bmw", "mercedes", "xe máy", "động cơ", "lái xe", "cao tốc", "giao thông")),
    ("sport", ("bóng đá", "u23", "world cup", "premier league", "cầu thủ", "hlv", "bàn thắng", "vô địch", "sea games", "tennis", "pickleball", "olympic")),
    ("beauty_health", ("làm đẹp", "thẩm mỹ", "da mặt", "chăm sóc da", "skincare", "son môi", "tóc", "sức khỏe", "bác sĩ", "dinh dưỡng", "giảm cân")),
    ("showbiz", ("ca sĩ", "diễn viên", "hoa hậu", "nghệ sĩ", "showbiz", "concert", "mv ", "điện ảnh", "phim ", "rapper", "sao việt")),
    ("weather_disaster", ("bão ", "lũ lụt", "ngập lụt", "nắng nóng", "rét đậm", "động đất", "thiên tai", "áp thấp", "mưa lớn")),
    ("tech_ai", ("trí tuệ nhân tạo", " ai ", "iphone", "apple", "samsung", "google", "openai", "chip ", "robot", "công nghệ")),
    ("policy_society", ("nghị định", "chính phủ", "quốc hội", "luật ", "phạt nguội", "bộ giáo dục", "bộ y tế", "sân bay", "metro", "quy định")),
    ("world_news", ("mỹ ", "trung quốc", "nga ", "ukraine", "trump", "châu âu", "nhật bản", "hàn quốc", "trung đông")),
)


def extract_content_tags(
    *,
    title_tiktok: str = "",
    hook: str = "",
    script_voice: str = "",
    story_type: str = "",
    hook_type: str = "",
    edit_mode: str = "",
    have_frame: bool = False,
    duration_sec: float = 0.0,
    source_type: str = "",
    channel_id: str = "",
    beats_count: int = 0,
) -> dict[str, str]:
    """Gắn nhãn cấu trúc 6 chiều cho mọi video để tầng tự học biết VÌ SAO một video thắng/thua:
    1. hook_type: kiểu hook (number / conflict / question / warning / impact / result)
    2. narrative_structure: cấu trúc kể chuyện
    3. visual_type: loại hình ảnh / khung dựng
    4. pacing_style: nhịp chuyển cảnh & tiết tấu câu chữ
    5. topic_cluster: cụm chủ đề thực tế
    6. source_type: nguồn gốc nội dung
    """
    hook_clean = str(hook or title_tiktok or "").strip()
    hook_low = hook_clean.lower()
    script_clean = str(script_voice or "").strip()
    script_low = script_clean.lower()
    st_clean = str(story_type or "").strip().lower()
    src_clean = str(source_type or "unknown").strip().lower()
    em_clean = str(edit_mode or "").strip().lower()
    ch_clean = _clean_channel_id(channel_id).lower()

    # 1. hook_type
    ht = str(hook_type or "").strip().lower()
    if not ht or ht not in {"number", "conflict", "question", "warning", "impact", "result", "curiosity"}:
        if "?" in hook_clean or any(k in hook_low for k in ("vì sao", "tại sao", "liệu ", "có thực sự")):
            ht = "question"
        elif any(k in hook_low for k in ("cảnh báo", "nguy cơ", "cẩn thận", "bị phạt", "cấm ", "mất trắng")):
            ht = "warning"
        elif any(k in hook_low for k in ("nhưng", "tuy nhiên", "bất ngờ", "trái ngược", "tranh cãi", "không ngờ")):
            ht = "conflict"
        elif re.search(r"\d", hook_clean):
            ht = "number"
        elif any(k in hook_low for k in ("tác động", "thay đổi", "túi tiền", "người dân", "ảnh hưởng", "giá ")):
            ht = "impact"
        else:
            ht = "result"

    # 2. narrative_structure
    if not script_clean or em_clean in {"hook_then_original", "title_only"}:
        narrative = "hook_intro_clip"
    elif len(re.findall(r"\bnăm\s+(?:19|20)\d{2}\b", script_low)) >= 3:
        narrative = "timeline_chronology"
    elif st_clean == "explainer":
        narrative = "explainer_breakdown"
    elif st_clean == "human_story":
        narrative = "human_arc"
    elif any(k in script_low for k in ("tuy nhiên", "trái ngược", "nhưng thực tế", "bất ngờ là")):
        narrative = "contrast_reveal"
    elif any(k in script_low for k in ("ảnh hưởng", "tác động", "người dân", "cảnh báo", "khuyến cáo")):
        narrative = "problem_impact"
    else:
        narrative = "breaking_report"

    # 3. visual_type
    if "article" in src_clean:
        visual = "article_ai_broll"
    elif em_clean in {"hook_then_original", "title_only"}:
        visual = "original_clip_hook_intro"
    elif have_frame and ("no_frame" in em_clean or "clean" in em_clean):
        visual = "intro_frame_body_clean"
    elif have_frame:
        visual = "framed_source_video"
    elif "no_frame" in em_clean:
        visual = "clean_video_voiceover"
    else:
        visual = "source_video_remix"

    # 4. pacing_style
    wc = _word_count(script_clean)
    sentences = [s for s in re.split(r"[.!?]+", script_clean) if _word_count(s) >= 3]
    avg_sent_len = (wc / len(sentences)) if sentences else 0.0
    dur = float(duration_sec or 0.0)
    if not script_clean or em_clean in {"hook_then_original", "title_only"}:
        pacing = "clip_passthrough"
    elif (0 < dur < 32) or (0 < avg_sent_len <= 14.5) or beats_count >= 9:
        pacing = "fast_punchy"
    elif (32 <= dur <= 62) or (115 <= wc <= 165 and avg_sent_len <= 23.0):
        pacing = "news_bulletin_standard"
    else:
        pacing = "slow_narrative"

    # 5. topic_cluster
    surface = f" {title_tiktok} {hook_clean} {script_clean[:400]} ".lower()
    topic = ""
    for cluster_name, keywords in _TOPIC_CLUSTER_RULES:
        if any(kw in surface for kw in keywords):
            topic = cluster_name
            break
    if not topic:
        channel_default_cluster = {
            "adsup_sport": "sport",
            "gbn.car.24h": "automotive",
            "tintucthammy24h": "beauty_health",
            "showbiz124h": "showbiz",
            "taichinh24444h": "finance_economy",
        }
        topic = channel_default_cluster.get(ch_clean, "general_news")

    return {
        "hook_type": ht,
        "narrative_structure": narrative,
        "visual_type": visual,
        "pacing_style": pacing,
        "topic_cluster": topic,
        "source_type": src_clean,
    }


def make_stable_content_id(
    *,
    source_type: str = "",
    source_url: str = "",
    channel_id: str = "",
    production_job_id: str = "",
    title: str = "",
) -> str:
    """Derive a deterministic 16-char content_id when source_url, job_id, or title is available (A01)."""
    import hashlib

    job_clean = str(production_job_id or "").strip()
    url_clean = str(source_url or "").strip()
    title_clean = normalize_match_text(title)
    ch_clean = _clean_channel_id(channel_id).lower()
    src_clean = str(source_type or "").strip().lower()
    if job_clean:
        seed = f"job:{job_clean}|{ch_clean}"
    elif url_clean:
        seed = f"src:{src_clean}|{url_clean}|{ch_clean}"
    elif title_clean:
        seed = f"title:{src_clean}|{title_clean}|{ch_clean}"
    else:
        return uuid.uuid4().hex[:16]
    return hashlib.sha256(seed.encode("utf-8", errors="ignore")).hexdigest()[:16]


def record_production_item(
    *,
    channel_id: str,
    source_type: str,
    source_name: str = "",
    source_url: str = "",
    title_tiktok: str = "",
    hook: str = "",
    script_voice: str = "",
    story_type: str = "",
    hook_type: str = "",
    tone: str = "",
    music_mood: str = "",
    edit_mode: str = "",
    have_frame: bool = False,
    have_frame_ai: bool | None = None,
    have_frame_opencv: bool | None = None,
    frame_intervals: list[dict[str, Any]] | None = None,
    duration_sec: float = 0.0,
    drive_link: str = "",
    sheet_row: int | None = None,
    playbook_version: int = 0,
    prompt_directive_version: int = 0,
    template_version: str = "",
    config_version: str = "",
    encode_passes: int | None = None,
    layout_strategy: str = "",
    publish_status: str = "published",
    video_id: str = "",
    experiment_id: str = "",
    experiment_variant: str = "",
    content_id: str = "",
    decision_id: str = "",
    production_job_id: str = "",
    created_at: str = "",
    beats_count: int = 0,
    editorial_rubric_score: int | None = None,
    content_tags: Mapping[str, Any] | None = None,
    deduplicate: bool = True,
    path: str | Path = DEFAULT_LEDGER_PATH,
) -> dict[str, Any]:
    """Ghi 1 dòng video đã sản xuất thành công vào sổ cái (thread-safe, không làm lỗi pipeline)."""
    clean_channel = _clean_channel_id(channel_id) or "Adsupnews"
    clean_title = str(title_tiktok or "").strip()
    clean_hook = str(hook or "").strip()
    clean_script = str(script_voice or "").strip()
    target = Path(path)
    auto_pb_ver, auto_dir_ver, auto_pb_enabled = _resolve_active_prompt_state(
        clean_channel, target.parent
    )
    resolved_pb_ver = int(playbook_version or 0) or (auto_pb_ver if auto_pb_enabled else 0)
    resolved_dir_ver = int(prompt_directive_version or 0) or auto_dir_ver
    inferred_tags = extract_content_tags(
        title_tiktok=clean_title,
        hook=clean_hook,
        script_voice=clean_script,
        story_type=story_type,
        hook_type=hook_type,
        edit_mode=edit_mode,
        have_frame=have_frame,
        duration_sec=duration_sec,
        source_type=source_type,
        channel_id=clean_channel,
        beats_count=beats_count,
    )
    if isinstance(content_tags, Mapping):
        for k, v in content_tags.items():
            if str(v or "").strip():
                inferred_tags[str(k)] = str(v).strip()

    resolved_content_id = (
        str(content_id or "").strip()
        or make_stable_content_id(
            source_type=source_type,
            source_url=source_url,
            channel_id=clean_channel,
            production_job_id=production_job_id,
        )
    )
    resolved_have_frame = bool(have_frame_opencv if have_frame_opencv is not None else have_frame)
    entry: dict[str, Any] = {
        "content_id": resolved_content_id,
        "decision_id": str(decision_id or "").strip(),
        "production_job_id": str(production_job_id or "").strip(),
        "video_id": str(video_id or "").strip(),
        "channel_id": clean_channel,
        "source_type": str(source_type or "unknown").strip().lower(),
        "source_name": str(source_name or "").strip(),
        "source_url": str(source_url or "").strip(),
        "title_tiktok": clean_title,
        "hook": clean_hook,
        "script_voice": clean_script[:2500],
        "story_type": str(story_type or "").strip().lower(),
        "hook_type": inferred_tags["hook_type"],
        "tone": str(tone or "").strip(),
        "music_mood": str(music_mood or "").strip().lower(),
        "edit_mode": str(edit_mode or "").strip().lower(),
        "have_frame": resolved_have_frame,
        "have_frame_ai": bool(have_frame_ai) if have_frame_ai is not None else None,
        "have_frame_opencv": bool(have_frame_opencv) if have_frame_opencv is not None else None,
        "frame_intervals": list(frame_intervals or []),
        "duration_sec": round(max(0.0, float(duration_sec or 0.0)), 2),
        "hook_word_count": _word_count(clean_hook),
        "script_word_count": _word_count(clean_script),
        "content_tags": inferred_tags,
        "editorial_rubric_score": int(editorial_rubric_score) if editorial_rubric_score is not None else None,
        "drive_link": str(drive_link or "").strip(),
        "sheet_row": int(sheet_row) if sheet_row not in (None, "") else None,
        "publish_status": str(publish_status or "published").strip().lower(),
        "playbook_version": resolved_pb_ver,
        "prompt_directive_version": resolved_dir_ver,
        "template_version": str(template_version or "").strip(),
        "config_version": str(config_version or "").strip(),
        "encode_passes": int(encode_passes) if encode_passes is not None else None,
        "layout_strategy": str(layout_strategy or "").strip(),
        "hermes_prompt_active": bool(auto_pb_enabled or resolved_pb_ver > 0 or resolved_dir_ver > 0),
        "experiment_id": str(experiment_id or "").strip(),
        "experiment_variant": str(experiment_variant or "").strip(),
        "created_at": str(created_at or "").strip() or _utc_now(),
    }

    with _LOCK:
        target.parent.mkdir(parents=True, exist_ok=True)
        if deduplicate and target.exists():
            # A01 idempotency: avoid duplicate ledger rows when same content_id/production_job_id is re-recorded
            try:
                existing_lines = target.read_text(encoding="utf-8", errors="replace").splitlines()
                for raw_line in reversed(existing_lines[-500:]):
                    if not raw_line.strip():
                        continue
                    try:
                        prev = json.loads(raw_line)
                    except json.JSONDecodeError:
                        continue
                    if not isinstance(prev, dict):
                        continue
                    same_cid = bool(resolved_content_id and prev.get("content_id") == resolved_content_id)
                    same_job = bool(
                        entry["production_job_id"]
                        and prev.get("production_job_id") == entry["production_job_id"]
                        and _clean_channel_id(prev.get("channel_id")).lower() == clean_channel.lower()
                    )
                    if same_cid or same_job:
                        prev["duplicate_skipped"] = True
                        return prev
            except OSError:
                pass
        with target.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(entry, ensure_ascii=False) + "\n")
    return entry


def load_production_ledger(
    *,
    channel_id: str | None = None,
    path: str | Path = DEFAULT_LEDGER_PATH,
    limit: int | None = None,
) -> list[dict[str, Any]]:
    """Đọc toàn bộ (hoặc theo kênh) bản ghi từ sổ cái sản xuất."""
    target = Path(path)
    if not target.exists():
        return []
    clean_target = _clean_channel_id(channel_id).lower() if channel_id else ""
    items: list[dict[str, Any]] = []
    with _LOCK:
        with target.open("r", encoding="utf-8", errors="replace") as handle:
            for line in handle:
                line = line.strip()
                if not line:
                    continue
                try:
                    obj = json.loads(line)
                except Exception:
                    continue
                if not isinstance(obj, Mapping):
                    continue
                if clean_target and _clean_channel_id(obj.get("channel_id")).lower() != clean_target:
                    continue
                items.append(dict(obj))
    if limit and limit > 0:
        return items[-limit:]
    return items


def load_historical_candidates_for_channel(
    channel_id: str,
    *,
    ledger_path: str | Path = DEFAULT_LEDGER_PATH,
    fingerprints_path: str | Path | None = None,
    chatgpt_logs_dir: str | Path | None = None,
) -> list[dict[str, Any]]:
    """Gộp bản ghi từ Production Ledger + dữ liệu lịch sử (story_fingerprints, chatgpt_logs)
    để khớp được ngay cả các video đã sản xuất trước khi bật Ledger."""
    clean_target = _clean_channel_id(channel_id).lower()
    merged: list[dict[str, Any]] = []
    seen_keys: set[str] = set()

    def _add(item: dict[str, Any]) -> None:
        title_norm = normalize_match_text(item.get("title_tiktok") or item.get("hook") or "")
        url = str(item.get("source_url") or "").strip()
        key = f"{title_norm[:80]}|{url[:120]}"
        if not title_norm and not url:
            return
        if key in seen_keys:
            return
        seen_keys.add(key)
        merged.append(item)

    # 1. Ưu tiên cao nhất: Production Ledger mới
    for row in load_production_ledger(channel_id=channel_id, path=ledger_path):
        _add(row)

    # 2. Lịch sử ChatGPT logs (có đầy đủ hook, title_tiktok, script_voice, story_type, tone)
    logs_dir = Path(chatgpt_logs_dir) if chatgpt_logs_dir else (PROJECT_ROOT / "data" / "chatgpt_logs")
    if logs_dir.is_dir():
        try:
            log_files = sorted(logs_dir.glob("*.json"), key=lambda p: p.stat().st_mtime, reverse=True)[:400]
        except OSError:
            log_files = []
        for p in log_files:
            try:
                data = json.loads(p.read_text(encoding="utf-8", errors="replace"))
            except Exception:
                continue
            if not isinstance(data, Mapping):
                continue
            ch = _clean_channel_id(data.get("id_tiktok") or "").lower()
            if clean_target and ch != clean_target:
                continue
            parsed = data.get("parsed_result")
            if not isinstance(parsed, Mapping):
                continue
            if str(parsed.get("should_make_video", True)).lower() == "false":
                continue
            title = str(parsed.get("title_tiktok") or "").strip()
            hook = str(parsed.get("selected_hook") or parsed.get("hook") or "").strip()
            if not (title or hook):
                continue
            src_url = str(data.get("source_url") or "").strip()
            raw_st = str(data.get("source_type") or "").strip().lower()
            if "creator_facebook" in src_url or "facebook.com" in src_url:
                inferred_source = "facebook_group" if "/groups/" in src_url else "facebook_page"
            elif raw_st == "article":
                inferred_source = "article"
            else:
                inferred_source = raw_st or "tiktok"
            _add(
                {
                    "content_id": f"cgpt_{p.stem}",
                    "channel_id": _clean_channel_id(data.get("id_tiktok") or channel_id),
                    "source_type": inferred_source,
                    "source_name": "",
                    "source_url": src_url,
                    "title_tiktok": title or hook,
                    "hook": hook or title,
                    "script_voice": str(parsed.get("script_voice") or "")[:2500],
                    "story_type": str(parsed.get("story_type") or "").strip().lower(),
                    "hook_type": str(parsed.get("hook_type") or "").strip().lower(),
                    "tone": str(parsed.get("tone") or "").strip(),
                    "music_mood": str(parsed.get("music_mood") or "").strip().lower(),
                    "edit_mode": "",
                    "have_frame": bool(parsed.get("have_frame", False)),
                    "duration_sec": 0.0,
                    "hook_word_count": _word_count(hook or title),
                    "script_word_count": _word_count(parsed.get("script_voice") or ""),
                    "created_at": str(data.get("timestamp") or ""),
                }
            )

    # 3. Fallback: story_fingerprints.json (có title + url + channel_id của cả Bài Báo & FB)
    fp_path = Path(fingerprints_path) if fingerprints_path else (PROJECT_ROOT / "data" / "story_fingerprints.json")
    if fp_path.is_file():
        try:
            fp_list = json.loads(fp_path.read_text(encoding="utf-8", errors="replace"))
        except Exception:
            fp_list = []
        if isinstance(fp_list, list):
            for entry in fp_list:
                if not isinstance(entry, Mapping):
                    continue
                ch = _clean_channel_id(entry.get("channel_id") or "").lower()
                if clean_target and ch != clean_target:
                    continue
                raw_title = str(entry.get("title") or "").strip()
                parts = [p.strip() for p in raw_title.split("|") if p.strip()]
                title = parts[0] if parts else raw_title
                hook = parts[1] if len(parts) > 1 else title
                url = str(entry.get("url") or "").strip()
                if "facebook.com/groups/" in url:
                    inferred_source = "facebook_group"
                elif "facebook.com" in url:
                    inferred_source = "facebook_page"
                elif "tiktok.com" in url:
                    inferred_source = "tiktok"
                else:
                    inferred_source = "article"
                created_ts = entry.get("created_at")
                created_iso = ""
                if isinstance(created_ts, (int, float)) and created_ts > 0:
                    try:
                        created_iso = datetime.fromtimestamp(float(created_ts), tz=timezone.utc).isoformat(timespec="seconds")
                    except (OSError, OverflowError, ValueError):
                        created_iso = ""
                _add(
                    {
                        "content_id": f"fp_{abs(hash((ch, url, title))) % 10**10}",
                        "channel_id": _clean_channel_id(entry.get("channel_id") or channel_id),
                        "source_type": inferred_source,
                        "source_name": "",
                        "source_url": url,
                        "title_tiktok": title,
                        "hook": hook,
                        "script_voice": "",
                        "story_type": "",
                        "hook_type": "",
                        "tone": "",
                        "music_mood": "",
                        "edit_mode": "",
                        "have_frame": False,
                        "duration_sec": 0.0,
                        "hook_word_count": _word_count(hook),
                        "script_word_count": 0,
                        "created_at": created_iso,
                    }
                )

    return merged
