"""Hermes-style Self-Learning Critic & Versioned Playbook Engine (Gemini 3 Flash / 2.5 Flash).

Luồng hoạt động:
1. Đọc số liệu đã đồng bộ từ TikTok Analytics Dashboard (http://127.0.0.1:4000)
   và Sổ cái sản xuất (Production Ledger) cho toàn bộ các nguồn (Bài Báo, FB Page,
   FB Group, TikTok, Telegram).
2. Chỉ gửi TEXT (Top video thắng vs Bottom video flop + bảng nguồn + khung giờ vàng)
   sang Gemini API (ưu tiên Gemini 3 Flash, tự động fallback sang Gemini 2.5 Flash).
3. Xuất Playbook bài học theo từng kênh:
   - Chế độ Bán tự động (mặc định): lưu vào `pending_playbook` chờ duyệt 1 nút trên Web Hub.
   - Chế độ Tự động hoàn toàn: tự áp dụng luôn + tự Rollback nếu hiệu suất giảm > 15%.
4. Khi được duyệt/áp dụng, tự động đồng bộ `prompt_lessons` vào `data/channel_learning.json`
   để `prompt_builder.py`, `hook_mode.py` và `title_mode.py` bơm vào mọi nguồn nội dung.
"""

from __future__ import annotations

import json
import os
import re
import threading
import urllib.error
import urllib.request
from copy import deepcopy
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Callable, Mapping

from shared.core.channel_learning import (
    DEFAULT_CHANNEL_LEARNING_PATH,
    ChannelLearningStore,
)
from shared.core.gemini_keys import (
    GeminiKeyRotatableError,
    execute_with_gemini_keys,
    has_any_gemini_api_key,
    is_gemini_key_rotatable_error,
)
from shared.core.metrics_collector import (
    DEFAULT_SYNCED_METRICS_PATH,
    HUB_TO_ANALYTICS_CHANNELS,
    load_synced_metrics,
    sync_all_channels_metrics,
)


PROJECT_ROOT = Path(__file__).resolve().parents[3]
DEFAULT_PLAYBOOKS_PATH = PROJECT_ROOT / "data" / "ai_learning_playbooks.json"
DEFAULT_TOPIC_CACHE_PATH = PROJECT_ROOT / "data" / "topic_classification_cache.json"
DEFAULT_MODELS = (
    "gemini-3.5-flash-lite",
    "gemini-3-flash-preview",
    "gemini-2.5-flash",
)
MIN_VALID_SAMPLES_FOR_PROMPT = 30
MIN_COMPARISON_GROUP_SIZE = 10
MAX_ACTIVE_LESSONS = 3
RULE_TTL_DAYS = 14
_LOCK = threading.RLock()


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _clean_channel_id(value: Any) -> str:
    return str(value or "").replace("@", "").strip()


def _load_env_value(key: str) -> str:
    val = str(os.environ.get(key) or "").strip()
    if val:
        return val
    env_file = PROJECT_ROOT / ".env"
    if env_file.is_file():
        for line in env_file.read_text(encoding="utf-8", errors="replace").splitlines():
            stripped = line.strip()
            if stripped.startswith(f"{key}="):
                raw = stripped.split("=", 1)[1].strip().strip('"').strip("'")
                if raw:
                    return raw
    return ""


def _extract_json_object(raw_text: str) -> dict[str, Any]:
    text = str(raw_text or "").strip()
    if not text:
        raise ValueError("Phản hồi Gemini trống.")
    text = re.sub(r"^```(?:json)?\s*", "", text, flags=re.IGNORECASE)
    text = re.sub(r"\s*```$", "", text)
    try:
        parsed = json.loads(text)
        if isinstance(parsed, dict):
            return parsed
    except Exception:
        pass
    start = text.find("{")
    end = text.rfind("}")
    if start != -1 and end > start:
        parsed = json.loads(text[start : end + 1])
        if isinstance(parsed, dict):
            return parsed
    raise ValueError("Không trích xuất được JSON hợp lệ từ Gemini.")


def call_gemini_text_json(
    prompt: str,
    *,
    api_key: str | None = None,
    models: tuple[str, ...] | None = None,
    timeout: float = 45.0,
) -> tuple[dict[str, Any], str]:
    """Gọi Gemini API (chỉ TEXT) với tự động xoay vòng nhiều API Key khi hết quota + fallback model."""
    configured = _load_env_value("GEMINI_LEARNING_MODEL")
    model_chain: list[str] = []
    if configured:
        model_chain.append(configured)
    for m in (models or DEFAULT_MODELS):
        if m not in model_chain:
            model_chain.append(m)

    payload = json.dumps(
        {
            "contents": [{"role": "user", "parts": [{"text": prompt}]}],
            "generationConfig": {
                "temperature": 0.3,
                "responseMimeType": "application/json",
            },
        },
        ensure_ascii=False,
    ).encode("utf-8")

    def _call_with_key(current_key: str) -> tuple[dict[str, Any], str]:
        last_error = ""
        rotatable_error: tuple[int | None, str, str, int] | None = None
        for model_name in model_chain:
            url = (
                f"https://generativelanguage.googleapis.com/v1beta/models/"
                f"{model_name}:generateContent?key={current_key}"
            )
            req = urllib.request.Request(
                url,
                data=payload,
                method="POST",
                headers={"Content-Type": "application/json"},
            )
            try:
                with urllib.request.urlopen(req, timeout=timeout) as resp:
                    body = json.loads(resp.read().decode("utf-8", errors="replace"))
                candidates = body.get("candidates") or []
                if not candidates:
                    raise RuntimeError(f"Model {model_name} không trả về candidates.")
                parts = ((candidates[0].get("content") or {}).get("parts") or [])
                raw_text = "".join(str(p.get("text") or "") for p in parts if isinstance(p, Mapping))
                return _extract_json_object(raw_text), model_name
            except urllib.error.HTTPError as http_err:
                err_body = ""
                try:
                    err_body = http_err.read().decode("utf-8", errors="replace")[:300]
                except Exception:
                    pass
                last_error = f"{model_name} HTTP {http_err.code}: {err_body}"
                should_rotate, reason, cooldown_sec = is_gemini_key_rotatable_error(
                    http_err.code, err_body
                )
                if should_rotate:
                    # Invalid key fails immediately across all models -> rotate key right away
                    if reason == "invalid_api_key":
                        raise GeminiKeyRotatableError(
                            last_error,
                            status_code=http_err.code,
                            reason=reason,
                            cooldown_seconds=cooldown_sec,
                        ) from http_err
                    if rotatable_error is None:
                        rotatable_error = (http_err.code, last_error, reason, cooldown_sec)
                # 404 (model chưa bật/đổi tên), 402/403/429 (hết credit/quota), 500/503 -> thử model/key kế tiếp
                if http_err.code in {400, 402, 403, 404, 429, 500, 503}:
                    continue
                raise RuntimeError(last_error) from http_err
            except Exception as exc:
                last_error = f"{model_name}: {exc}"
                should_rotate, reason, cooldown_sec = is_gemini_key_rotatable_error(None, last_error)
                if should_rotate and rotatable_error is None:
                    rotatable_error = (None, last_error, reason, cooldown_sec)
                continue

        if rotatable_error is not None:
            code, msg, reason, cd_sec = rotatable_error
            raise GeminiKeyRotatableError(
                msg,
                status_code=code,
                reason=reason,
                cooldown_seconds=cd_sec,
            )
        raise RuntimeError(f"Tất cả model Gemini đều thất bại. Lỗi cuối: {last_error}")

    return execute_with_gemini_keys(
        _call_with_key,
        explicit_api_key=api_key,
        purpose="Gemini Text JSON",
    )


def _topic_video_key(item: Mapping[str, Any]) -> str:
    vid = str(item.get("video_id") or "").strip()
    if vid:
        return vid
    title = re.sub(r"\s+", " ", str(item.get("hook") or item.get("title") or "").strip().lower())
    return f"title:{title[:96]}" if title else ""


def _load_topic_classification_cache(
    cache_path: str | Path = DEFAULT_TOPIC_CACHE_PATH,
) -> dict[str, dict[str, dict[str, Any]]]:
    p = Path(cache_path)
    if not p.is_file():
        return {}
    try:
        data = json.loads(p.read_text(encoding="utf-8", errors="replace"))
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def _save_topic_classification_cache(
    payload: Mapping[str, Any],
    cache_path: str | Path = DEFAULT_TOPIC_CACHE_PATH,
) -> None:
    p = Path(cache_path)
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(".tmp")
    with _LOCK:
        tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
        os.replace(tmp, p)


def _evaluate_video_topic_fit(
    channel_id: str,
    item: Mapping[str, Any],
    *,
    cached_verdict: Mapping[str, Any] | None = None,
) -> tuple[bool, bool, str]:
    """Evaluate whether a video belongs to `channel_id`'s niche topic.

    Returns `(is_on_topic, is_ambiguous, reason)` using an owner-biased decision rule:
    - Cached Gemini semantic verdicts take top precedence.
    - Pure ad/PR spam (`should_skip`) is always rejected.
    - 0-score default fallback to `Adsupnews` NEVER falsely drops a niche channel's own articles/TikToks;
      only general-news YouTube Shorts with zero niche keywords are flagged off-topic (and ambiguous for batch AI).
    - Cross-channel overrides require a decisive score margin (no tie drops, no single-word hijacks on Adsupnews).
    """
    clean_ch = _clean_channel_id(channel_id)
    if not clean_ch:
        return True, False, "no_channel"

    if isinstance(cached_verdict, Mapping) and isinstance(cached_verdict.get("on_topic"), bool):
        return bool(cached_verdict["on_topic"]), False, "cached_semantic"

    title = str(item.get("hook") or item.get("title") or "").strip()
    script = str(item.get("script_voice") or "").strip()
    if not title and not script:
        return True, False, "empty_text"

    try:
        from shared.core.channels.router import resolve_tiktok_source_hint, route_vnego_video
    except Exception:
        return True, False, "router_unavailable"

    source_name = str(item.get("source_name") or item.get("source_url") or "").strip()
    source_hint = resolve_tiktok_source_hint(source_name)
    src_type = str(item.get("source_type") or "").strip().lower()

    decision = route_vnego_video(
        title=title,
        category=source_hint,
        transcript=script[:800],
        use_ai=False,
    )
    if decision.get("should_skip"):
        # Kịch bản cảnh báo rủi ro thường nhắc tới từ "quảng cáo" theo nghĩa
        # phản biện (ví dụ: "đừng để lời quảng cáo thay thế tư vấn y khoa").
        # Không được vì một từ trong transcript mà loại nhầm toàn bộ video
        # đúng ngách khỏi kho học. Chỉ coi là PR/spam chắc chắn khi tiêu đề tự
        # nó cũng kích hoạt gate; nếu không, phân tuyến lại bằng tiêu đề.
        title_decision = route_vnego_video(
            title=title,
            category=source_hint,
            transcript="",
            use_ai=False,
        )
        if title_decision.get("should_skip"):
            return False, False, "ad_or_pr"
        decision = title_decision

    routed = _clean_channel_id(decision.get("channel_id"))
    scores_raw = decision.get("scores") if isinstance(decision.get("scores"), Mapping) else {}
    scores = {str(k).lower(): float(v or 0.0) for k, v in scores_raw.items()}
    clean_lower = clean_ch.lower()
    routed_lower = routed.lower()
    owner_score = scores.get(clean_lower, 0.0)
    routed_score = scores.get(routed_lower, 0.0)
    is_default_fallback = bool(decision.get("is_default_fallback"))

    # Case 1: 0-score default fallback to Adsupnews (router found no strong keywords at all)
    if is_default_fallback:
        if clean_lower == "adsupnews":
            return True, False, "default_general"
        if src_type == "youtube" and owner_score <= 0.0:
            # General YouTube Shorts shared round-robin onto a niche channel: keep out of Topic tier,
            # mark ambiguous so batch Gemini can verify if it's actually on-niche.
            return False, True, "youtube_general_unmatched"
        # Trust the channel's own articles/TikToks/FB sources instead of false-dropping on missing keywords
        return True, True, "owner_trusted_fallback"

    # Case 2: Router agrees with the owning channel
    if not routed_lower or routed_lower == clean_lower:
        return True, False, "matched_owner"

    # Case 3: Router prefers another channel — require decisive proof before dropping!
    if clean_lower == "adsupnews":
        # Protect viral social stories on Adsupnews from single-keyword hijacks (e.g. 1 mention of "ô tô")
        if routed_score >= 6.0 and (routed_score - owner_score) >= 3.5:
            return False, False, f"clear_niche:{routed}"
        return True, routed_score >= 3.0, "adsupnews_general_ok"

    # For the 5 niche channels:
    if decision.get("method") == "rule_legal_guard":
        return False, False, "legal_guard_adsupnews"

    if routed_lower == "adsupnews":
        # Clear disaster/war/crime/police/general-news content with zero niche signal -> off-topic
        if owner_score <= 0.0 and routed_score >= 3.0:
            return False, src_type not in ("youtube", "vnego"), "clear_general_news"
        if routed_score >= 4.5 and (routed_score - owner_score) >= 3.0:
            return False, True, "strong_general_news"
        return True, True, "owner_tie_or_weak_general"

    # Another niche channel scored higher: require clear margin (>= 4.5 and lead >= 2.5)
    if routed_score >= 4.5 and (routed_score - owner_score) >= 2.5:
        return False, True, f"clear_other_niche:{routed}"
    return True, True, "owner_tie_or_weak_other_niche"


def classify_ambiguous_videos_batch_gemini(
    channel_id: str,
    videos: list[Mapping[str, Any]],
    *,
    gemini_fn: Callable[[str], tuple[dict[str, Any], str]] | None = None,
    cache_path: str | Path = DEFAULT_TOPIC_CACHE_PATH,
    max_batch: int = 40,
) -> dict[str, dict[str, Any]]:
    """Classify uncached ambiguous videos for `channel_id` in ONE batched Gemini JSON call & persist cache.

    Each video is semantically classified at most once per channel and cached on disk; falls back
    silently to deterministic Phương án 1 rules when offline or without `GEMINI_API_KEY`.
    """
    clean_ch = _clean_channel_id(channel_id)
    if not clean_ch or not videos:
        return {}

    full_cache = _load_topic_classification_cache(cache_path)
    ch_cache = dict(full_cache.get(clean_ch) or {})
    enriched_videos = _enrich_videos_with_recent_scripts(
        clean_ch,
        [dict(v) for v in videos if isinstance(v, Mapping)],
    )

    pending_items: list[dict[str, str]] = []
    for raw in enriched_videos:
        vkey = _topic_video_key(raw)
        if not vkey or vkey in ch_cache:
            continue
        _on_topic, is_ambiguous, _reason = _evaluate_video_topic_fit(clean_ch, raw)
        if not is_ambiguous:
            continue
        title = str(raw.get("hook") or raw.get("title") or "").strip()
        if not title:
            continue
        pending_items.append(
            {
                "id": vkey,
                "source_type": str(raw.get("source_type") or ""),
                "title": title[:160],
                "excerpt": str(raw.get("script_voice") or "").strip()[:220],
            }
        )
        if len(pending_items) >= max_batch:
            break

    if not pending_items:
        return ch_cache

    caller = gemini_fn
    if caller is None:
        if not has_any_gemini_api_key():
            return ch_cache
        caller = call_gemini_text_json

    identity = _channel_identity_guard_text(clean_ch)
    prompt = (
        f"Bạn là biên tập viên kiểm duyệt chủ đề cho kênh TikTok '{clean_ch}'.\n"
        f"ĐỊNH VỊ CHỦ ĐỀ KÊNH: {identity}\n\n"
        "Hãy phân loại từng video trong danh sách dưới đây: `on_topic = true` nếu nội dung PHÙ HỢP "
        "với định vị kênh (kể cả góc tiếp cận đời sống/trải nghiệm liên quan tới ngành của kênh), "
        "và `on_topic = false` nếu nội dung HOÀN TOÀN LỆCH NGÀNH (VD: tin phạm nhân trốn trại đăng vào kênh thể thao, "
        "tin xe thu gom rác đăng vào kênh thẩm mỹ, tin tòa án hình sự đăng vào kênh showbiz).\n\n"
        f"DANH SÁCH VIDEO ({len(pending_items)} mục):\n"
        + json.dumps(pending_items, ensure_ascii=False)
        + '\n\nChỉ trả về JSON thuần: {"items": [{"id": "...", "on_topic": true, "reason": "ngắn gọn <= 12 từ"}]}'
    )
    try:
        parsed, model_used = caller(prompt)
        rows = parsed.get("items") if isinstance(parsed, Mapping) else None
        if isinstance(rows, list):
            now_iso = _utc_now()
            changed = False
            for row in rows:
                if not isinstance(row, Mapping):
                    continue
                rid = str(row.get("id") or "").strip()
                if not rid or not isinstance(row.get("on_topic"), bool):
                    continue
                ch_cache[rid] = {
                    "on_topic": bool(row["on_topic"]),
                    "reason": str(row.get("reason") or "")[:120],
                    "model": str(model_used or "gemini"),
                    "cached_at": now_iso,
                }
                changed = True
            if changed:
                # Cap per-channel cache to most recent 1200 entries
                if len(ch_cache) > 1200:
                    keys_keep = list(ch_cache.keys())[-1200:]
                    ch_cache = {k: ch_cache[k] for k in keys_keep}
                full_cache[clean_ch] = ch_cache
                _save_topic_classification_cache(full_cache, cache_path)
    except Exception:
        pass
    return ch_cache


def partition_videos_for_learning(
    channel_id: str,
    videos: list[Mapping[str, Any]],
    *,
    topic_cache: Mapping[str, Mapping[str, Any]] | None = None,
    enrich_scripts: bool = True,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]], int]:
    """Split channel videos into two learning tiers:

    - Tier 2 (`on_topic`): Strictly on-niche videos used for topic rules, sample gate & winning hooks.
    - Tier 1 (`off_topic_craft`): Non-PR off-topic videos (e.g. general YouTube Shorts on niche channels)
      preserved strictly for Hook/pacing craft reference without contaminating niche topic rules.
    Returns `(on_topic, off_topic_craft, dropped_count)`.
    """
    clean_ch = _clean_channel_id(channel_id)
    raw_list = [dict(v) for v in (videos or []) if isinstance(v, Mapping)]
    if not raw_list or not clean_ch:
        return raw_list, [], 0

    if enrich_scripts:
        raw_list = _enrich_videos_with_recent_scripts(clean_ch, raw_list)

    cache_map = topic_cache
    if cache_map is None:
        cache_map = _load_topic_classification_cache().get(clean_ch) or {}

    on_topic: list[dict[str, Any]] = []
    off_topic_craft: list[dict[str, Any]] = []
    dropped = 0

    from shared.core.editorial.domestic_scope import evaluate_domestic_life_scope

    for item in raw_list:
        # P0 Mandatory Scope Guard: NEVER let Hermes learn topic rules, winning hooks, OR craft patterns
        # from out-of-scope old high-view videos (politics, state agencies, policies, fines, courts, foreign)!
        scope_check = evaluate_domestic_life_scope(
            title=str(item.get("title") or item.get("title_tiktok") or ""),
            hook=str(item.get("hook") or ""),
            script_voice=str(item.get("script_voice") or ""),
            description=str(item.get("description") or ""),
            url=str(item.get("url") or item.get("source_url") or ""),
            stage="hermes_learning",
        )
        if scope_check.decision != "ALLOW":
            dropped += 1
            continue
        vkey = _topic_video_key(item)
        cached = cache_map.get(vkey) if vkey and isinstance(cache_map, Mapping) else None
        is_ok, _ambig, reason = _evaluate_video_topic_fit(clean_ch, item, cached_verdict=cached)
        if is_ok:
            on_topic.append(item)
        else:
            dropped += 1
            if reason != "ad_or_pr":
                off_topic_craft.append(item)

    return on_topic, off_topic_craft, dropped


def _filter_on_topic_videos(
    channel_id: str,
    videos: list[Mapping[str, Any]],
    *,
    topic_cache: Mapping[str, Mapping[str, Any]] | None = None,
    enrich_scripts: bool = True,
    allow_min_fallback: bool = True,
) -> tuple[list[dict[str, Any]], int]:
    """Lọc bỏ các video lệch chủ đề kênh khỏi tập mẫu tự học (tránh nhiễm độc Playbook).

    Sử dụng luật ưu tiên kênh sở hữu (không vứt oan bài rơi vào fallback mặc định, không vứt bài hòa điểm,
    không để 1 từ khóa lẻ cướp bài viral của Adsupnews) kết hợp cache phân loại ngữ nghĩa Gemini.
    """
    raw_list = [dict(v) for v in (videos or []) if isinstance(v, Mapping)]
    if not raw_list or not _clean_channel_id(channel_id):
        return raw_list, 0

    kept, _craft, dropped = partition_videos_for_learning(
        channel_id,
        raw_list,
        topic_cache=topic_cache,
        enrich_scripts=enrich_scripts,
    )
    # P0: Nếu lọc quá chặt làm rỗng tập mẫu, chỉ fallback sang tập ĐÃ LOẠI bỏ bài ngoài phạm vi đời sống trong nước
    if allow_min_fallback and len(kept) < 2 and len(raw_list) >= 2:
        from shared.core.editorial.domestic_scope import evaluate_domestic_life_scope

        in_scope_raw = [
            it
            for it in raw_list
            if evaluate_domestic_life_scope(
                title=str(it.get("title") or it.get("title_tiktok") or ""),
                hook=str(it.get("hook") or ""),
                script_voice=str(it.get("script_voice") or ""),
                description=str(it.get("description") or ""),
                url=str(it.get("url") or it.get("source_url") or ""),
                stage="hermes_learning",
            ).decision
            == "ALLOW"
        ]
        return in_scope_raw, len(raw_list) - len(in_scope_raw)
    return kept, dropped


def _load_recent_chatgpt_scripts(channel_id: str, limit: int = 80) -> list[dict[str, Any]]:
    """Đọc các kịch bản thật vừa sinh trong `data/chatgpt_logs` cho kênh để đối chiếu câu chữ."""
    logs_dir = PROJECT_ROOT / "data" / "chatgpt_logs"
    if not logs_dir.is_dir():
        return []
    clean_ch = _clean_channel_id(channel_id)
    pattern = f"chatgpt_*_{clean_ch}.json"
    files = sorted(logs_dir.glob(pattern), key=lambda p: p.stat().st_mtime, reverse=True)[:limit]
    results: list[dict[str, Any]] = []
    for path in files:
        try:
            data = json.loads(path.read_text(encoding="utf-8", errors="replace"))
            pr = data.get("parsed_result")
            if not isinstance(pr, Mapping):
                continue
            title = str(pr.get("title_tiktok") or "").strip()
            hook = str(pr.get("hook") or pr.get("selected_hook") or "").strip()
            script = str(pr.get("script_voice") or "").strip()
            if not title and not hook:
                continue
            results.append(
                {
                    "timestamp": str(data.get("timestamp") or ""),
                    "source_type": str(data.get("source_type") or ""),
                    "title_tiktok": title,
                    "hook": hook,
                    "script_voice": script,
                    "should_make_video": bool(pr.get("should_make_video", True)),
                    "quality_score": pr.get("quality_score", 0),
                }
            )
        except Exception:
            continue
    return results


def _enrich_videos_with_recent_scripts(
    channel_id: str,
    videos: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    """Bổ sung `hook` và `script_voice` thật từ `chatgpt_logs` nếu bản ghi Analytics bị thiếu kịch bản."""
    missing = [v for v in videos if not str(v.get("script_voice") or "").strip()]
    if not missing:
        return videos
    recent = _load_recent_chatgpt_scripts(channel_id, limit=100)
    if not recent:
        return videos

    def _tokset(txt: str) -> set[str]:
        return {w for w in re.findall(r"[0-9a-zA-ZÀ-ỹ]{2,}", str(txt or "").lower())}

    indexed = [(_tokset(f"{r['title_tiktok']} {r['hook']}"), r) for r in recent if r.get("script_voice")]
    for vid in missing:
        vtoks = _tokset(str(vid.get("hook") or vid.get("title") or ""))
        if len(vtoks) < 3:
            continue
        best_r = None
        best_ratio = 0.0
        for rtoks, rec in indexed:
            if not rtoks:
                continue
            inter = len(vtoks & rtoks)
            ratio = inter / max(1, min(len(vtoks), len(rtoks)))
            if ratio > best_ratio:
                best_ratio = ratio
                best_r = rec
        if best_r and best_ratio >= 0.55:
            vid["hook"] = best_r["hook"] or vid.get("hook") or vid.get("title")
            vid["script_voice"] = best_r["script_voice"]
    return videos


def _channel_identity_guard_text(channel_id: str) -> str:
    """Mô tả định vị chủ đề bắt buộc (P0: CHỈ tin đời sống trong nước) để khóa Critic không bao giờ học lệch phạm vi."""
    guards = {
        "Adsupnews": "CHỈ tin đời sống trong nước Việt Nam gần gũi (gia đình, chợ và bữa cơm, nghề nghiệp, trường lớp, nhà ở, mẹo tiêu dùng, chuyện tử tế, du lịch, ẩm thực; TUYỆT ĐỐI LOẠI chính trị, cơ quan nhà nước, chính sách, pháp luật, xử phạt, vụ án, tin quốc tế).",
        "adsup_sport": "CHỈ thể thao phong trào và thể thao trong nước (cầu lông, pickleball, chạy bộ, bóng đá Việt Nam; TUYỆT ĐỐI LOẠI tin chính trị, pháp luật, giải quốc tế ngoài Việt Nam).",
        "gbn.car.24h": "CHỈ xe gia đình, gara, chi phí bảo dưỡng/nuôi xe, trải nghiệm đi xa trong nước (TUYỆT ĐỐI LOẠI quy định mức phạt, đăng kiểm, thủ tục sang tên, tai nạn nước ngoài).",
        "showbiz124h": "CHỈ văn hóa giải trí Việt Nam, hậu trường phim Việt, nghệ sĩ trong nước (TUYỆT ĐỐI LOẠI phát ngôn chính trị, vụ kiện, điều tra, tin sao nước ngoài).",
        "taichinh24444h": "CHỈ giá chợ, hóa đơn thực tế, chi tiêu gia đình, mẹo tiêu dùng và ngân sách trong nước (TUYỆT ĐỐI LOẠI quy định nhà nước về giá, trợ cấp, thuế, BHXH, chính sách, chính trị).",
        "tintucthammy24h": "CHỈ chăm sóc tóc/da hằng ngày, thói quen làm đẹp, mẹo chăm sóc cá nhân trong nước (TUYỆT ĐỐI LOẠI xử phạt, tranh chấp pháp lý, nội dung nước ngoài).",
    }
    return guards.get(_clean_channel_id(channel_id), "CHỈ bám sát tin đời sống trong nước Việt Nam đúng chủ đề kênh.")


def _sanitize_playbook_lessons(channel_id: str, lessons: list[str]) -> list[str]:
    """Loại bỏ các câu bài học tự mâu thuẫn thời lượng chuẩn (13s vs 50-55s), lệch chủ đề hoặc ngoài phạm vi P0 đời sống trong nước."""
    from shared.core.editorial.domestic_scope import evaluate_domestic_life_scope

    clean_ch = _clean_channel_id(channel_id).lower()
    out: list[str] = []
    for raw in lessons:
        text = str(raw or "").strip()
        if not text:
            continue
        low = text.lower()
        # P0 Mandatory Scope Guard: never keep Hermes lessons/winning hooks derived from OOS topics
        if evaluate_domestic_life_scope(title=text, stage="hermes_learning").decision != "ALLOW":
            continue
        # Chặn hướng dẫn thời lượng sai (VD: "10 giây tiếp theo" gây mâu thuẫn với chuẩn 50-55s)
        if re.search(r"\b(10|12|15)\s*giây\s*tiếp\s*theo\b", low):
            text = re.sub(
                r"\b(10|12|15)\s*giây\s*tiếp\s*theo\b",
                "phần thân bài 35-40 giây tiếp theo",
                text,
                flags=re.IGNORECASE,
            )
        # Chặn nhiễm độc chủ đề ở kênh Tài chính
        if clean_ch == "taichinh24444h" and any(
            bad in low for bad in ("đồ sinh tồn 72 giờ", "chiến tranh việt nam", "ứng phó thiên tai", "rét dưới 13 độ")
        ):
            continue
        out.append(text)
    return out


def build_critic_prompt(
    channel_id: str,
    channel_metrics: Mapping[str, Any],
    *,
    previous_playbook: Mapping[str, Any] | None = None,
    topic_cache: Mapping[str, Mapping[str, Any]] | None = None,
) -> str:
    """Dựng prompt TEXT sắc gọn cho Hermes Critic Agent phân tích 2 tầng:
    - Tầng 2 (Chủ đề & Top/Flop): video ĐÚNG chủ đề kênh.
    - Tầng 1 (Kỹ thuật Hook/Nhịp kể): tham chiếu thêm video đa nguồn đạt view cao (cấm học chủ đề lệch).
    """
    display_name = channel_metrics.get("display_name") or channel_id
    all_videos = list(channel_metrics.get("videos") or [])
    raw_top = list(channel_metrics.get("top_videos") or [])
    raw_bottom = list(channel_metrics.get("bottom_videos") or [])

    filtered_off_topic = 0
    off_topic_craft: list[dict[str, Any]] = []
    if all_videos:
        clean_all, off_topic_craft, filtered_off_topic = partition_videos_for_learning(
            channel_id,
            all_videos,
            topic_cache=topic_cache,
            enrich_scripts=True,
        )
        if len(clean_all) < 2 and len(all_videos) >= 2:
            clean_all = [dict(v) for v in all_videos]
            filtered_off_topic = 0
        ranked = sorted(
            clean_all,
            key=lambda v: (float(v.get("performance_score", 0) or 0), int(v.get("views", 0) or 0)),
            reverse=True,
        )
        top_videos = ranked[:5]
        bottom_videos = list(reversed(ranked[-5:])) if len(ranked) >= 5 else list(reversed(ranked))
    else:
        top_videos, d1 = _filter_on_topic_videos(channel_id, raw_top, topic_cache=topic_cache)
        bottom_videos, d2 = _filter_on_topic_videos(channel_id, raw_bottom, topic_cache=topic_cache)
        filtered_off_topic = d1 + d2
        top_videos = top_videos[:5]
        bottom_videos = bottom_videos[:5]

    top_videos = _enrich_videos_with_recent_scripts(channel_id, top_videos)
    bottom_videos = _enrich_videos_with_recent_scripts(channel_id, bottom_videos)

    # Nhóm riêng: Top kéo Like & Comment (tỷ lệ tương tác/tranh luận cao nhất đúng chủ đề)
    engagement_pool = clean_all if all_videos else top_videos
    top_engagement_videos = sorted(
        [
            v
            for v in engagement_pool
            if (int(v.get("comments", 0) or 0) >= 1 or int(v.get("likes", 0) or 0) >= 5)
            and int(v.get("views", 0) or 0) >= 50
        ],
        key=lambda v: (
            (
                int(v.get("comments", 0) or 0) * 8.0
                + int(v.get("shares", 0) or 0) * 5.0
                + int(v.get("likes", 0) or 0)
            )
            / max(100.0, float(v.get("views", 0) or 0)),
            int(v.get("comments", 0) or 0),
            int(v.get("likes", 0) or 0),
        ),
        reverse=True,
    )[:3]
    top_engagement_videos = _enrich_videos_with_recent_scripts(channel_id, top_engagement_videos)

    # Tầng 1: Chọn tối đa 3 video đa nguồn có view vượt trội chỉ để học cấu trúc Hook/Open Loop
    median_v = float(channel_metrics.get("median_views", 0) or 0)
    craft_threshold = max(250.0, median_v * 1.2)
    craft_winners = sorted(
        [v for v in off_topic_craft if float(v.get("views", 0) or 0) >= craft_threshold],
        key=lambda v: (int(v.get("views", 0) or 0), float(v.get("performance_score", 0) or 0)),
        reverse=True,
    )[:3]

    source_breakdown = channel_metrics.get("source_breakdown") or []
    best_hours = (channel_metrics.get("best_posting_hours") or [])[:5]

    def _fmt_video(v: Mapping[str, Any], idx: int) -> str:
        source_title = str(v.get("title") or "").strip()[:180]
        enriched_hook = str(v.get("hook") or "").strip()[:180]
        hook_text = source_title or enriched_hook
        script_preview = str(v.get("script_voice") or "").strip()[:320]
        tags = v.get("content_tags") if isinstance(v.get("content_tags"), Mapping) else {}
        tag_str = (
            f"hook={tags.get('hook_type', '')}, story={tags.get('narrative_structure', '')}, "
            f"visual={tags.get('visual_type', '')}, pacing={tags.get('pacing_style', '')}, "
            f"topic={tags.get('topic_cluster', '')}"
            if tags
            else ""
        )
        rubric_s = v.get("editorial_rubric_score")
        rubric_str = f" | rubric={rubric_s}/100" if rubric_s is not None else ""
        parts = [
            f"{idx}. [{v.get('source_type', 'unknown')}] "
            f"views={v.get('views', 0)} | likes={v.get('likes', 0)} | "
            f"comments={v.get('comments', 0)} | shares={v.get('shares', 0)} | "
            f"score={v.get('performance_score', 0)}/100{rubric_str}",
            f"   Hook/Title: {hook_text}",
        ]
        if enriched_hook and enriched_hook.casefold() != hook_text.casefold():
            parts.append(f"   Hook kịch bản thật: {enriched_hook}")
        if tag_str:
            parts.append(f"   Nhãn cấu trúc: {tag_str}")
        if script_preview:
            parts.append(f"   Script thật: {script_preview}")
        return "\n".join(parts)

    top_block = "\n".join(_fmt_video(v, i + 1) for i, v in enumerate(top_videos)) or "(Chưa có)"
    bottom_block = "\n".join(_fmt_video(v, i + 1) for i, v in enumerate(bottom_videos)) or "(Chưa có)"
    engagement_block = ""
    if top_engagement_videos:
        eng_lines = "\n".join(_fmt_video(v, i + 1) for i, v in enumerate(top_engagement_videos))
        engagement_block = (
            "\nTOP VIDEO KÉO LIKE & BÌNH LUẬN CAO NHẤT (PHÂN TÍCH ĐIỂM GÂY TRANH LUẬN / CẢM XÚC):\n"
            f"{eng_lines}\n"
        )
    craft_block = ""
    if craft_winners:
        craft_lines = "\n".join(_fmt_video(v, i + 1) for i, v in enumerate(craft_winners))
        craft_block = (
            "\nTÍN HIỆU KỸ THUẬT HOOK/NHỊP KỂ TỪ VIDEO ĐA NGUỒN "
            "(Tầng 1 — CHỈ học cách mở đầu/tạo nút thắt, TUYỆT ĐỐI KHÔNG đưa chủ đề hay ví dụ này vào quy tắc ngách):\n"
            f"{craft_lines}\n"
        )
    source_block = json.dumps(source_breakdown, ensure_ascii=False)
    hours_block = json.dumps(best_hours, ensure_ascii=False)
    identity_guard = _channel_identity_guard_text(channel_id)

    prev_block = ""
    if previous_playbook:
        prev_views = float(previous_playbook.get("baseline_median_views", 0) or 0)
        prev_score = float(previous_playbook.get("baseline_median_score", 0) or 0)
        cur_views = float(channel_metrics.get("median_views", 0) or 0)
        cur_score = float(channel_metrics.get("median_score", 0) or 0)
        delta_views = cur_views - prev_views
        delta_score = round(cur_score - prev_score, 2)
        prev_block = (
            f"\nSO SÁNH HIỆU SUẤT SO VỚI PLAYBOOK PHIÊN BẢN TRƯỚC:\n"
            f"- Median views: {prev_views} -> {cur_views} (chênh {delta_views:+.0f})\n"
            f"- Median score: {prev_score} -> {cur_score} (chênh {delta_score:+.2f})\n"
            + json.dumps(
                {
                    "do_rules": previous_playbook.get("do_rules", []),
                    "avoid_rules": previous_playbook.get("avoid_rules", []),
                },
                ensure_ascii=False,
            )
            + "\n"
        )

    schema = {
        "summary": "Tóm tắt 2-3 câu tình hình hiệu suất kênh, hiệu quả so với phiên bản trước và phát hiện quan trọng nhất về yếu tố kéo View + Like/Comment.",
        "do_rules": [
            "Công thức VIẾT CỤ THỂ (cấu trúc câu Hook gây tranh luận 2 chiều, cách tạo nút thắt, câu chốt kéo bình luận — tối đa 5 dòng, KHÔNG viết khẩu hiệu chung chung)"
        ],
        "avoid_rules": [
            "Lỗi CÂU CHỮ cụ thể rút từ nhóm Flop cần cấm (VD: lặp tiêu đề, dùng cụm sáo 'gây chú ý/khiến dân mạng thích thú', mở thân bài kiểu 'Vụ việc xảy ra tại...' — tối đa 5 dòng)"
        ],
        "winning_hooks": [
            "2-3 mẫu câu Hook 10-16 từ trích từ đúng Top video thắng ĐÚNG CHỦ ĐỀ của kênh"
        ],
        "losing_examples": [
            "2-3 mẫu câu Hook/Title từ nhóm FLOP + 1 vế ngắn giải thích vì sao nhạt để AI né"
        ],
        "source_advice": "Nhận xét nguồn nào (Bài Báo / FB Page / FB Group / TikTok / YouTube / VNE-GO / DT360) đang kéo hiệu suất tốt nhất.",
        "prompt_lessons": [
            "ĐÚNG 2-3 CÔNG THỨC VIẾT THỰC CHIẾN sắc gọn, áp dụng được ngay cho MỌI bài (ưu tiên Hook mở đầu tạo tranh luận/tranh cãi 2 chiều kéo Like & Comment, kèm ví dụ đối chiếu Nhạt -> Cuốn; TUYỆT ĐỐI KHÔNG viết lại luật thời lượng 50-55s hay khẩu hiệu chung chung)."
        ],
    }

    return (
        f"Bạn là Giám đốc nội dung (Hermes Content Critic Agent) của kênh TikTok '{display_name}' ({channel_id}).\n"
        f"ĐỊNH VỊ CHỦ ĐỀ CỨNG CỦA KÊNH: {identity_guard}\n\n"
        "Nhiệm vụ: Đối chiếu câu chữ thực tế (Hook + Script) giữa nhóm Top View, Top Like/Comment và Bottom Flop "
        "để rút ra CÔNG THỨC VIẾT THỰC CHIẾN giúp tăng mạnh View, Like và Bình luận.\n\n"
        f"TỔNG QUAN KÊNH:\n"
        f"- Tổng video phân tích: {channel_metrics.get('total_videos', 0)} "
        f"(khớp kịch bản gốc: {channel_metrics.get('matched_videos', 0)} | đã tách riêng video lệch chủ đề: {filtered_off_topic})\n"
        f"- Trung vị lượt xem (median_views): {channel_metrics.get('median_views', 0)}\n"
        f"- Trung vị điểm hiệu suất (median_score): {channel_metrics.get('median_score', 0)}/100\n"
        f"- Hiệu suất theo từng nguồn: {source_block}\n"
        f"- Khung giờ đăng hiệu quả nhất: {hours_block}\n"
        f"{prev_block}\n"
        f"TOP VIDEO THẮNG ĐẬM NHẤT (ĐÚNG CHỦ ĐỀ KÊNH):\n{top_block}\n"
        f"{engagement_block}\n"
        f"TOP VIDEO HIỆU SUẤT THẤP NHẤT (FLOP):\n{bottom_block}\n"
        f"{craft_block}\n"
        "YÊU CẦU BẮT BUỘC:\n"
        "1. TUYỆT ĐỐI bám đúng định vị chủ đề kênh ở trên; KHÔNG bao giờ đưa ví dụ hay bài học chủ đề từ video lệch ngành.\n"
        "2. CẤM VIẾT KHẨU HIỆU MƠ HỒ trong `prompt_lessons`: KHÔNG lặp lại quy định thời lượng 50-55s (hệ thống đã có sẵn), KHÔNG chỉ khuyên chọn đề tài chung chung.\n"
        "3. MỖI MỤC trong `prompt_lessons` phải là 1 CÔNG THỨC CÂU CHỮ ÁP DỤNG ĐƯỢC NGAY để kéo View + Like + Comment:\n"
        "   - Hook 2 giây đầu (tin thường): BẮT BUỘC tạo TÒ MÒ / DỄ HIỂU LẦM NHẸ MUỐN XEM CHO RÕ hoặc TRANH LUẬN 2 CHIỀU ngay từ câu mở đầu (VD: 'A hay B?', 'Đáng khen hay quá đà?', 'Tưởng ... ai ngờ ...', đối chiếu con số gây sốc) — dựa trên dữ kiện thật, cấm bịa.\n"
        "   - LẰN RANH ĐỎ: TUYỆT ĐỐI KHÔNG đề xuất bài học hay ví dụ nhắc đến/ám chỉ chính trị, Đảng, Nhà nước, cơ quan công quyền; với TIN BUỒN (tai nạn thương vong, tang lễ, mất mát, thiên tai chết người) bắt buộc giữ giọng NGHIÊM TÚC, CHUẨN XÁC, không gây hiểu lầm hay câu tranh cãi.\n"
        "   - Chỉ rõ cụm sáo rỗng / lối mở biên bản hành chính cần CẤM từ nhóm Flop (VD: 'gây chú ý', 'khiến dân mạng thích thú', 'Vụ việc xảy ra tại...').\n"
        "   - Nêu cách chốt cuối bài bằng 1 câu hỏi/quan điểm 2 chiều tự nhiên cho tin thường (và lời kết trang trọng cho tin buồn) để kích hoạt người xem vào bình luận & bấm tim (không CTA sáo rỗng).\n"
        "4. Trả về DUY NHẤT JSON thuần đúng cấu trúc:\n"
        + json.dumps(schema, ensure_ascii=False, indent=2)
    )


def compute_valid_sample_stats(
    channel_id: str,
    channel_metrics: Mapping[str, Any],
    *,
    topic_cache: Mapping[str, Mapping[str, Any]] | None = None,
) -> tuple[int, int, int]:
    """Tính số mẫu hợp lệ thực tế (sau khi lọc lệch chủ đề) và cỡ nhóm so sánh tối thiểu.

    Trả về `(valid_sample_size, comparison_group_min_size, filtered_off_topic)`.
    """
    all_videos = list(channel_metrics.get("videos") or [])
    if all_videos:
        clean_all, dropped = _filter_on_topic_videos(
            channel_id,
            all_videos,
            topic_cache=topic_cache,
            enrich_scripts=True,
            allow_min_fallback=False,
        )
        valid_count = len(clean_all)
        return valid_count, valid_count // 2, dropped

    total = int(channel_metrics.get("total_videos", 0) or 0)
    return total, total // 2, 0


def _build_expiring_rules(
    lessons: list[str],
    *,
    evidence_samples: int,
    ttl_days: int = RULE_TTL_DAYS,
) -> list[dict[str, Any]]:
    now_dt = datetime.now(timezone.utc)
    exp_dt = now_dt + timedelta(days=max(1, ttl_days))
    created_iso = now_dt.isoformat(timespec="seconds")
    expires_iso = exp_dt.isoformat(timespec="seconds")
    return [
        {
            "rule": item,
            "created_at": created_iso,
            "expires_at": expires_iso,
            "ttl_days": int(ttl_days),
            "evidence_samples": int(evidence_samples),
        }
        for item in lessons[:MAX_ACTIVE_LESSONS]
        if str(item).strip()
    ]


def _normalize_critic_output(
    raw: Mapping[str, Any],
    *,
    channel_metrics: Mapping[str, Any],
    model_used: str,
    channel_id: str = "",
    topic_cache: Mapping[str, Mapping[str, Any]] | None = None,
) -> dict[str, Any]:
    def _str_list(val: Any, limit: int) -> list[str]:
        if not isinstance(val, list):
            return []
        return [str(x).strip() for x in val if str(x).strip()][:limit]

    resolved_ch = channel_id or str(channel_metrics.get("channel_id") or "")
    valid_samples, min_group_size, dropped_off_topic = compute_valid_sample_stats(
        resolved_ch, channel_metrics, topic_cache=topic_cache
    )
    eligible_for_prompt = (
        valid_samples >= MIN_VALID_SAMPLES_FOR_PROMPT
        and min_group_size >= MIN_COMPARISON_GROUP_SIZE
    )

    do_rules = _sanitize_playbook_lessons(resolved_ch, _str_list(raw.get("do_rules"), 5))
    avoid_rules = _sanitize_playbook_lessons(resolved_ch, _str_list(raw.get("avoid_rules"), 5))
    winning_hooks = _sanitize_playbook_lessons(resolved_ch, _str_list(raw.get("winning_hooks"), 3))
    losing_examples = _str_list(raw.get("losing_examples"), 3)
    # Giới hạn cứng tối đa 3 bài học hoạt động cho mỗi kênh để tránh công thức hóa
    prompt_lessons = _sanitize_playbook_lessons(resolved_ch, _str_list(raw.get("prompt_lessons"), 6))[:MAX_ACTIVE_LESSONS]
    source_advice = str(raw.get("source_advice") or "").strip()
    summary = str(raw.get("summary") or "").strip()

    if not prompt_lessons:
        prompt_lessons = ([f"NÊN: {r}" for r in do_rules[:2]] + [f"TRÁNH: {r}" for r in avoid_rules[:1]])[:MAX_ACTIVE_LESSONS]

    active_rules = _build_expiring_rules(prompt_lessons, evidence_samples=valid_samples)
    best_hours = [int(h["hour"]) for h in (channel_metrics.get("best_posting_hours") or [])[:3] if "hour" in h]
    return {
        "created_at": _utc_now(),
        "expires_at": active_rules[0]["expires_at"] if active_rules else "",
        "rule_ttl_days": RULE_TTL_DAYS,
        "model_used": model_used,
        "sample_size": int(channel_metrics.get("total_videos", 0) or 0),
        "valid_sample_size": valid_samples,
        "comparison_group_min_size": min_group_size,
        "filtered_off_topic_count": dropped_off_topic,
        "eligible_for_prompt": eligible_for_prompt,
        "learning_status": "ready" if eligible_for_prompt else "observe_only",
        "matched_videos": int(channel_metrics.get("matched_videos", 0) or 0),
        "baseline_median_views": float(channel_metrics.get("median_views", 0.0) or 0.0),
        "baseline_median_score": float(channel_metrics.get("median_score", 0.0) or 0.0),
        "best_posting_hours": best_hours,
        "summary": summary,
        "do_rules": do_rules,
        "avoid_rules": avoid_rules,
        "winning_hooks": winning_hooks,
        "losing_examples": losing_examples,
        "source_advice": source_advice,
        "prompt_lessons": [r["rule"] for r in active_rules],
        "active_rules": active_rules,
    }


def _find_last_real_playbook(state: Mapping[str, Any] | None) -> Mapping[str, Any] | None:
    """Tìm Playbook Gemini gần nhất (không phải statistical_fallback) để bảo toàn tri thức khi API lỗi."""
    if not isinstance(state, Mapping):
        return None
    candidates: list[Mapping[str, Any]] = []
    active = state.get("active_playbook")
    if isinstance(active, Mapping):
        candidates.append(active)
    versions = state.get("versions")
    if isinstance(versions, list):
        candidates.extend(v for v in reversed(versions) if isinstance(v, Mapping))
    for pb in candidates:
        model_used = str(pb.get("model_used") or "").strip()
        if model_used and model_used != "statistical_fallback":
            has_lessons = bool(pb.get("prompt_lessons") or pb.get("do_rules") or pb.get("winning_hooks"))
            if has_lessons:
                return pb
    return None


def _build_heuristic_playbook(
    channel_metrics: Mapping[str, Any],
    *,
    channel_id: str = "",
    previous_playbook: Mapping[str, Any] | None = None,
    topic_cache: Mapping[str, Mapping[str, Any]] | None = None,
) -> dict[str, Any]:
    """Playbook dự phòng khi Gemini API lỗi.

    Nếu kênh đã từng có Playbook học từ Gemini trước đó (`previous_playbook`),
    ưu tiên BẢO TOÀN nguyên vẹn các bài học thật (`do_rules`, `avoid_rules`,
    `winning_hooks`, `losing_examples`, `prompt_lessons`) và chỉ cập nhật số liệu
    mới — tuyệt đối không ghi đè xóa mất tri thức đã học bằng văn mẫu chung chung.
    """
    top_videos = (channel_metrics.get("top_videos") or [])[:5]
    best_hours = [int(h["hour"]) for h in (channel_metrics.get("best_posting_hours") or [])[:3] if "hour" in h]
    sources = channel_metrics.get("source_breakdown") or []
    source_advice = ""
    attributed = [s for s in sources if s.get("source_type") != "unattributed" and s.get("count", 0) >= 2]
    if attributed:
        best_src = attributed[0]
        source_advice = (
            f"Nguồn '{best_src['source_type']}' đang dẫn đầu với median {best_src['median_views']} views "
            f"và điểm {best_src['median_score']}/100."
        )

    prev = previous_playbook if isinstance(previous_playbook, Mapping) else None
    prev_is_real = bool(
        prev
        and str(prev.get("model_used") or "").strip() not in {"", "statistical_fallback"}
        and (prev.get("prompt_lessons") or prev.get("do_rules"))
    )
    if prev_is_real and prev is not None:
        preserved = _normalize_critic_output(
            {
                "summary": (
                    f"Cập nhật số liệu mới ({channel_metrics.get('total_videos', 0)} video, "
                    f"median {channel_metrics.get('median_views', 0)} views) và BẢO TOÀN bài học Gemini "
                    f"từ bản v{prev.get('version', '?')} do API tạm thời gián đoạn."
                ),
                "do_rules": list(prev.get("do_rules") or []),
                "avoid_rules": list(prev.get("avoid_rules") or []),
                "winning_hooks": list(prev.get("winning_hooks") or []),
                "losing_examples": list(prev.get("losing_examples") or []),
                "source_advice": source_advice or str(prev.get("source_advice") or ""),
                "prompt_lessons": list(prev.get("prompt_lessons") or []),
            },
            channel_metrics=channel_metrics,
            model_used="statistical_fallback",
            channel_id=channel_id,
            topic_cache=topic_cache,
        )
        preserved["preserved_from_version"] = prev.get("version")
        preserved["preserved_from_model"] = prev.get("model_used")
        return preserved

    winning_hooks = [
        str(v.get("hook") or v.get("title") or "").strip()[:120]
        for v in top_videos[:3]
        if str(v.get("hook") or v.get("title") or "").strip()
    ]
    do_rules = [
        "Mở đầu Hook trực diện vào chủ thể và tình huống gây chú ý trong 8-15 từ đầu tiên.",
        "Ưu tiên tin có yếu tố tranh luận hoặc lời khuyên thực tế để kéo tỷ lệ chia sẻ (shares/1000 views).",
    ]
    if best_hours:
        do_rules.append(
            "Khung giờ đăng đang có lượt xem trung bình cao nhất: "
            + ", ".join(f"{h}h" for h in best_hours)
            + "."
        )
    avoid_rules = [
        "Tránh câu mở đầu chung chung, vòng vo không nêu sự việc cụ thể trong 2 giây đầu.",
        "Tránh lặp lại chủ đề đã bão hòa trong 48 giờ gần nhất.",
    ]
    return _normalize_critic_output(
        {
            "summary": (
                f"Tổng hợp tự động từ {channel_metrics.get('total_videos', 0)} video "
                f"(median {channel_metrics.get('median_views', 0)} views)."
            ),
            "do_rules": do_rules,
            "avoid_rules": avoid_rules,
            "winning_hooks": winning_hooks,
            "source_advice": source_advice,
            "prompt_lessons": (do_rules[:2] + avoid_rules[:1])[:MAX_ACTIVE_LESSONS],
        },
        channel_metrics=channel_metrics,
        model_used="statistical_fallback",
        channel_id=channel_id,
        topic_cache=topic_cache,
    )


class SelfLearningStore:
    """Kho quản lý Playbook tự học có phiên bản, chế độ Bán tự động / Full-Auto và Rollback."""

    def __init__(
        self,
        path: str | Path = DEFAULT_PLAYBOOKS_PATH,
        channel_learning_path: str | Path = DEFAULT_CHANNEL_LEARNING_PATH,
    ):
        self.path = Path(path)
        self.channel_learning_path = Path(channel_learning_path)

    def _read(self) -> dict[str, dict[str, Any]]:
        if not self.path.is_file():
            return {}
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
            return data if isinstance(data, dict) else {}
        except Exception:
            return {}

    def _write(self, payload: Mapping[str, Any]) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        os.replace(tmp, self.path)

    def _default_channel_state(self, channel_id: str) -> dict[str, Any]:
        # P0 #1: Mặc định LUÔN là bán tự động (semi_auto) — không tự duyệt bài học vào prompt sản xuất.
        raw_auto = _load_env_value("LEARNING_AUTO_APPLY").strip().lower()
        default_auto = raw_auto in {"1", "true", "yes", "on"}
        return {
            "channel_id": channel_id,
            "mode": "full_auto" if default_auto else "semi_auto",
            "enabled": True,
            "active_version": 0,
            "active_playbook": None,
            "pending_playbook": None,
            "versions": [],
            "last_rollback": None,
            "updated_at": _utc_now(),
        }

    def get_channel(self, channel_id: str) -> dict[str, Any]:
        clean = _clean_channel_id(channel_id)
        with _LOCK:
            data = self._read()
            for key, val in data.items():
                if _clean_channel_id(key).lower() == clean.lower():
                    state = self._default_channel_state(clean)
                    state.update(val)
                    return deepcopy(state)
            return self._default_channel_state(clean)

    def list_channels(self) -> dict[str, dict[str, Any]]:
        with _LOCK:
            data = self._read()
            result: dict[str, dict[str, Any]] = {}
            for hub_id in HUB_TO_ANALYTICS_CHANNELS:
                result[hub_id] = self.get_channel(hub_id)
            for key in data:
                clean = _clean_channel_id(key)
                if clean and clean not in result:
                    result[clean] = self.get_channel(clean)
            return result

    def _save_channel(self, state: dict[str, Any]) -> dict[str, Any]:
        clean = _clean_channel_id(state["channel_id"])
        state["channel_id"] = clean
        state["updated_at"] = _utc_now()
        with _LOCK:
            data = self._read()
            existing_key = next(
                (k for k in data if _clean_channel_id(k).lower() == clean.lower()),
                clean,
            )
            data[existing_key] = state
            self._write(data)
        self._sync_to_channel_learning_store(state)
        return deepcopy(state)

    def _is_playbook_eligible(self, playbook: Mapping[str, Any] | None) -> tuple[bool, int, int]:
        if not playbook:
            return False, 0, 0
        raw_valid = playbook.get("valid_sample_size")
        valid_samples = int(raw_valid if raw_valid is not None else playbook.get("sample_size", 0) or 0)
        raw_min_grp = playbook.get("comparison_group_min_size")
        min_group = int(raw_min_grp if raw_min_grp is not None else valid_samples // 2)
        eligible = (
            valid_samples >= MIN_VALID_SAMPLES_FOR_PROMPT
            and min_group >= MIN_COMPARISON_GROUP_SIZE
        )
        return eligible, valid_samples, min_group

    def _sync_to_channel_learning_store(self, state: Mapping[str, Any]) -> None:
        """Đồng bộ Playbook đang kích hoạt vào `data/channel_learning.json`
        để `prompt_builder.py`, `hook_mode.py` và `title_mode.py` tự động đọc.

        TUYỆT ĐỐI không ép phồng `usable_sample_size`: chỉ kênh có đủ >=30 mẫu
        hợp lệ và >=10 video mỗi nhóm so sánh mới được đặt status='ready' và
        bật bơm vào prompt; kênh thiếu mẫu luôn ở trạng thái 'observe_only'.
        """
        channel_id = _clean_channel_id(state.get("channel_id"))
        active = state.get("active_playbook")
        store = ChannelLearningStore(str(self.channel_learning_path))
        if not active:
            if store.get(channel_id):
                store.delete(channel_id)
            return

        is_eligible, valid_samples, min_group = self._is_playbook_eligible(active)
        is_approved = bool(active.get("approved_at"))
        raw_enabled = bool(state.get("enabled", True))
        effective_enabled = raw_enabled and is_eligible and is_approved
        status = "ready" if is_eligible else "observe_only"

        raw_lessons = list(active.get("prompt_lessons") or [])[:MAX_ACTIVE_LESSONS]
        active_rules = list(active.get("active_rules") or [])[:MAX_ACTIVE_LESSONS]
        if not active_rules and raw_lessons:
            active_rules = _build_expiring_rules(
                raw_lessons,
                evidence_samples=valid_samples,
                ttl_days=int(active.get("rule_ttl_days") or RULE_TTL_DAYS),
            )
        capped_lessons = [str(r.get("rule") or "").strip() for r in active_rules if str(r.get("rule") or "").strip()] or raw_lessons
        expires_at = str(active.get("expires_at") or (active_rules[0]["expires_at"] if active_rules else ""))

        sample_size = int(active.get("sample_size", valid_samples) or valid_samples)
        record = {
            "learning_version": 4,
            "channel_id": channel_id,
            "status": status,
            "operator_approved": bool(active.get("approved_at")),
            "playbook_version": int(state.get("active_version", 1) or 1),
            "sample_size": sample_size,
            "usable_sample_size": valid_samples,
            "comparison_group_min_size": min_group,
            "min_required_samples": MIN_VALID_SAMPLES_FOR_PROMPT,
            "min_required_group_size": MIN_COMPARISON_GROUP_SIZE,
            "filtered_off_topic_count": int(active.get("filtered_off_topic_count", 0) or 0),
            "eligible_for_prompt": is_eligible,
            "prompt_lessons": capped_lessons[:MAX_ACTIVE_LESSONS],
            "active_rules": active_rules[:MAX_ACTIVE_LESSONS],
            "expires_at": expires_at,
            "rule_ttl_days": int(active.get("rule_ttl_days") or RULE_TTL_DAYS),
            "winning_hooks": list(active.get("winning_hooks") or [])[:3],
            "losing_examples": list(active.get("losing_examples") or [])[:3],
            "do_rules": list(active.get("do_rules") or [])[:5],
            "avoid_rules": list(active.get("avoid_rules") or [])[:5],
            "best_posting_hours": list(active.get("best_posting_hours") or []),
            "source_advice": str(active.get("source_advice") or ""),
            "model_used": str(active.get("model_used") or ""),
            "generated_at": str(active.get("created_at") or _utc_now()),
        }
        store.upsert(record, enabled=effective_enabled)

    def set_mode(self, channel_id: str, mode: str) -> dict[str, Any]:
        norm = str(mode or "").strip().lower()
        if norm not in {"semi_auto", "full_auto"}:
            raise ValueError("Chế độ chỉ nhận 'semi_auto' hoặc 'full_auto'.")
        state = self.get_channel(channel_id)
        state["mode"] = norm
        # Nếu chuyển sang full_auto và đã có active_playbook đủ mẫu -> bật tự động bơm prompt
        active = state.get("active_playbook")
        if norm == "full_auto" and active:
            eligible, _, _ = self._is_playbook_eligible(active)
            state["enabled"] = bool(eligible)
        return self._save_channel(state)

    def set_enabled(self, channel_id: str, enabled: bool) -> dict[str, Any]:
        state = self.get_channel(channel_id)
        state["enabled"] = bool(enabled)
        return self._save_channel(state)

    def propose_playbook(
        self,
        channel_id: str,
        playbook: dict[str, Any],
    ) -> dict[str, Any]:
        """P0 #1: Hermes Critic KHÔNG BAO GIỜ tự duyệt bài học sang `approved`.

        Mọi đề xuất mới của Hermes luôn được lưu vào `pending_playbook` với `status='proposed'`,
        chờ người vận hành bấm Duyệt (`approve_pending`) mới đi vào `active_playbook` và prompt sản xuất.
        """
        state = self.get_channel(channel_id)
        eligible, _, _ = self._is_playbook_eligible(playbook)
        stamped = dict(playbook)
        stamped.pop("approved_at", None)
        stamped["status"] = "proposed"
        stamped["proposed_version"] = int(state.get("active_version", 0) or 0) + 1
        stamped["learning_status"] = "ready" if eligible else "observe_only"
        stamped["eligible_for_prompt"] = eligible
        state["pending_playbook"] = stamped
        return self._save_channel(state)

    def approve_pending(
        self,
        channel_id: str,
        *,
        edited_prompt_lessons: list[str] | None = None,
        knowledge_db_path: str | Path | None = None,
    ) -> dict[str, Any]:
        state = self.get_channel(channel_id)
        pending = state.get("pending_playbook")
        if not pending:
            raise ValueError(f"Kênh {channel_id} không có Playbook chờ duyệt.")
        next_ver = int(state.get("active_version", 0) or 0) + 1
        approved = dict(pending)
        eligible, valid_samples, _ = self._is_playbook_eligible(approved)
        if edited_prompt_lessons is not None:
            cleaned = [str(x).strip() for x in edited_prompt_lessons if str(x).strip()][:MAX_ACTIVE_LESSONS]
            if cleaned:
                approved["prompt_lessons"] = cleaned
                approved["active_rules"] = _build_expiring_rules(
                    cleaned,
                    evidence_samples=valid_samples,
                    ttl_days=int(approved.get("rule_ttl_days") or RULE_TTL_DAYS),
                )
                approved["expires_at"] = approved["active_rules"][0]["expires_at"]
        else:
            lessons = list(approved.get("prompt_lessons") or [])[:MAX_ACTIVE_LESSONS]
            approved["prompt_lessons"] = lessons
            if not approved.get("active_rules") and lessons:
                approved["active_rules"] = _build_expiring_rules(
                    lessons,
                    evidence_samples=valid_samples,
                    ttl_days=int(approved.get("rule_ttl_days") or RULE_TTL_DAYS),
                )
                approved["expires_at"] = approved["active_rules"][0]["expires_at"]
        approved["version"] = next_ver
        approved["status"] = "approved"
        approved["approved_at"] = _utc_now()
        approved["approval_mode"] = "operator"
        approved["learning_status"] = "ready" if eligible else "observe_only"
        approved["eligible_for_prompt"] = eligible
        state["active_version"] = next_ver
        state["active_playbook"] = approved
        state["pending_playbook"] = None
        state["enabled"] = bool(eligible)
        state["versions"] = (state.get("versions") or [])[-19:] + [approved]
        saved = self._save_channel(state)
        # P0 #1: Khi người dùng duyệt Playbook, thăng hạng các bài học tương ứng trong KnowledgeVault từ proposed/testing -> approved
        if knowledge_db_path is not None or self.path == DEFAULT_PLAYBOOKS_PATH:
            try:
                from shared.core.learning.knowledge_vault import DEFAULT_KNOWLEDGE_DB_PATH, KnowledgeVault

                vault = KnowledgeVault(db_path=knowledge_db_path or DEFAULT_KNOWLEDGE_DB_PATH)
                vault.sync_playbook(channel_id, approved, source="critic_generated", approved=True)
            except Exception:
                pass
        return saved

    def reject_pending(self, channel_id: str) -> dict[str, Any]:
        state = self.get_channel(channel_id)
        state["pending_playbook"] = None
        return self._save_channel(state)

    def rollback(self, channel_id: str, *, target_version: int | None = None) -> dict[str, Any]:
        state = self.get_channel(channel_id)
        versions = list(state.get("versions") or [])
        current_ver = int(state.get("active_version", 0) or 0)
        if not versions:
            raise ValueError(f"Kênh {channel_id} chưa có lịch sử Playbook để rollback.")
        chosen = None
        if target_version is not None:
            chosen = next((v for v in versions if int(v.get("version", 0)) == int(target_version)), None)
        else:
            older = [v for v in versions if int(v.get("version", 0)) < current_ver]
            chosen = older[-1] if older else None
        if not chosen:
            raise ValueError("Không có phiên bản Playbook cũ hơn để rollback.")
        state["active_version"] = int(chosen["version"])
        state["active_playbook"] = dict(chosen)
        state["last_rollback"] = {
            "from_version": current_ver,
            "to_version": int(chosen["version"]),
            "at": _utc_now(),
        }
        return self._save_channel(state)

    def check_auto_rollback(
        self,
        channel_id: str,
        current_median_score: float,
        *,
        drop_threshold_ratio: float = 0.15,
    ) -> dict[str, Any] | None:
        """Nếu điểm trung vị giảm > 15% so với mốc baseline của bản đang chạy -> tự Rollback về bản trước."""
        state = self.get_channel(channel_id)
        active = state.get("active_playbook") or {}
        baseline = float(active.get("baseline_median_score", 0.0) or 0.0)
        if baseline <= 0 or current_median_score <= 0:
            return None
        if current_median_score < baseline * (1.0 - drop_threshold_ratio):
            try:
                return self.rollback(channel_id)
            except ValueError:
                return None
        return None


def run_critic_for_channel(
    channel_id: str,
    *,
    store: SelfLearningStore | None = None,
    metrics_path: str | Path = DEFAULT_SYNCED_METRICS_PATH,
    gemini_fn: Callable[[str], tuple[dict[str, Any], str]] | None = None,
    auto_sync_if_missing: bool = True,
    knowledge_db_path: str | Path | None = None,
    topic_cache: Mapping[str, Mapping[str, Any]] | None = None,
) -> dict[str, Any]:
    """Chạy 1 phiên tự học (Critic Agent) cho 1 kênh cụ thể."""
    store = store or SelfLearningStore()
    synced = load_synced_metrics(metrics_path)
    ch_metrics = (synced.get("channels") or {}).get(channel_id)
    if not ch_metrics and auto_sync_if_missing:
        synced = sync_all_channels_metrics(save_path=metrics_path)
        ch_metrics = (synced.get("channels") or {}).get(channel_id)
    if not ch_metrics:
        raise ValueError(f"Chưa có dữ liệu phân tích cho kênh '{channel_id}'. Hãy đồng bộ số liệu trước.")
    if int(ch_metrics.get("total_videos", 0) or 0) < 3:
        raise ValueError(
            f"Kênh '{channel_id}' mới có {ch_metrics.get('total_videos', 0)} video trên Analytics (cần tối thiểu 3 video)."
        )

    # Kiểm tra auto-rollback trước nếu đang ở Full-Auto
    store.check_auto_rollback(channel_id, float(ch_metrics.get("median_score", 0.0) or 0.0))

    # Phân loại ngữ nghĩa 1 lần theo lô cho các video mơ hồ & lưu cache vĩnh viễn (chỉ gọi live khi không mock gemini_fn)
    resolved_topic_cache: Mapping[str, Mapping[str, Any]] | None = topic_cache
    if resolved_topic_cache is None and gemini_fn is None and ch_metrics.get("videos"):
        resolved_topic_cache = classify_ambiguous_videos_batch_gemini(
            channel_id,
            list(ch_metrics.get("videos") or []),
        )

    prev_state = store.get_channel(channel_id)
    last_real_playbook = _find_last_real_playbook(prev_state)
    prompt = build_critic_prompt(
        channel_id,
        ch_metrics,
        previous_playbook=last_real_playbook or prev_state.get("active_playbook"),
        topic_cache=resolved_topic_cache,
    )

    caller = gemini_fn or call_gemini_text_json
    warning = ""
    try:
        raw_json, model_used = caller(prompt)
        playbook = _normalize_critic_output(
            raw_json,
            channel_metrics=ch_metrics,
            model_used=model_used,
            channel_id=channel_id,
            topic_cache=resolved_topic_cache,
        )
    except Exception as exc:
        warning = (
            f"Gemini API chưa phản hồi ({exc}) → đã bảo toàn bài học Gemini gần nhất và cập nhật số liệu mới."
            if last_real_playbook
            else f"Gemini API chưa phản hồi ({exc}) → dùng bản tổng hợp thống kê dự phòng."
        )
        playbook = _build_heuristic_playbook(
            ch_metrics,
            channel_id=channel_id,
            previous_playbook=last_real_playbook,
            topic_cache=resolved_topic_cache,
        )

    updated_state = store.propose_playbook(channel_id, playbook)

    # Đồng bộ tri thức dài hạn vào KnowledgeVault + kiểm chứng giả thuyết tự động
    vault_sync: dict[str, Any] = {"created": 0, "reinforced": 0}
    hypotheses_eval: dict[str, Any] = {"validated": [], "rejected": [], "pending": []}
    # Tránh unit test với store tạm làm rò rỉ dữ liệu vào live data/knowledge_vault.db
    should_sync_vault = knowledge_db_path is not None or store.path == DEFAULT_PLAYBOOKS_PATH
    if should_sync_vault:
        try:
            from shared.core.learning.knowledge_vault import DEFAULT_KNOWLEDGE_DB_PATH, KnowledgeVault

            vault = KnowledgeVault(db_path=knowledge_db_path or DEFAULT_KNOWLEDGE_DB_PATH)
            hypotheses_eval = vault.evaluate_hypotheses({channel_id: ch_metrics})
            # P0 #1: Hermes KHÔNG BAO GIỜ tự duyệt sang `approved` — mọi bài học mới từ Critic luôn là `proposed`
            synced_pb = updated_state.get("pending_playbook") or playbook
            vault_sync = vault.sync_playbook(
                channel_id,
                synced_pb,
                source="critic_generated",
                approved=False,
            )
            if (
                str(playbook.get("model_used") or "").strip() != "statistical_fallback"
                and playbook.get("prompt_lessons")
            ):
                top_lesson = str(playbook["prompt_lessons"][0]).strip()
                linked_ids = vault_sync.get("entry_ids") or []
                if len(top_lesson) >= 8:
                    raw_baseline = ch_metrics.get("median_watch_percentage")
                    vault.create_hypothesis(
                        channel_id=channel_id,
                        hypothesis=f"Áp dụng quy tắc mới: {top_lesson}",
                        target_metric="median_watch_percentage",
                        baseline_value=(
                            float(raw_baseline)
                            if raw_baseline is not None and float(raw_baseline) > 0
                            else None
                        ),
                        linked_entry_id=int(linked_ids[0]) if linked_ids else None,
                        min_wait_hours=48,
                    )
        except Exception:
            pass

    return {
        "channel_id": channel_id,
        "state": updated_state,
        "warning": warning,
        "vault_sync": vault_sync,
        "hypotheses_eval": hypotheses_eval,
    }


def enforce_governance_all_channels(
    *,
    playbooks_path: str | Path = DEFAULT_PLAYBOOKS_PATH,
    metrics_path: str | Path = DEFAULT_SYNCED_METRICS_PATH,
    channel_learning_path: str | Path = DEFAULT_CHANNEL_LEARNING_PATH,
    force_semi_auto: bool = True,
) -> dict[str, dict[str, Any]]:
    """Áp dụng quản trị mẫu thật cho toàn bộ 6 kênh:
    - Tính lại `valid_sample_size` & `comparison_group_min_size` từ snapshot Analytics thật.
    - Giới hạn tối đa 3 bài học hoạt động (`MAX_ACTIVE_LESSONS`) kèm hạn sử dụng 14 ngày (`RULE_TTL_DAYS`).
    - Kênh đủ >=30 mẫu hợp lệ & >=10/nhóm -> `ready` (chế độ `semi_auto`).
    - Kênh thiếu mẫu -> `observe_only` và tắt bơm vào prompt (`enabled=False`).
    """
    store = SelfLearningStore(
        path=playbooks_path,
        channel_learning_path=channel_learning_path,
    )
    synced = load_synced_metrics(metrics_path)
    channels_metrics = synced.get("channels") or {}
    summary: dict[str, dict[str, Any]] = {}

    for cid in HUB_TO_ANALYTICS_CHANNELS:
        state = store.get_channel(cid)
        ch_metrics = channels_metrics.get(cid) or {}
        valid_samples, min_group, dropped = compute_valid_sample_stats(cid, ch_metrics)
        eligible = (
            valid_samples >= MIN_VALID_SAMPLES_FOR_PROMPT
            and min_group >= MIN_COMPARISON_GROUP_SIZE
        )
        if force_semi_auto:
            state["mode"] = "semi_auto"

        for key in ("active_playbook", "pending_playbook"):
            pb = state.get(key)
            if not isinstance(pb, dict):
                continue
            sanitized_lessons = _sanitize_playbook_lessons(
                cid,
                [str(x).strip() for x in (pb.get("prompt_lessons") or []) if str(x).strip()],
            )[:MAX_ACTIVE_LESSONS]
            active_rules = _build_expiring_rules(
                sanitized_lessons,
                evidence_samples=valid_samples,
                ttl_days=RULE_TTL_DAYS,
            )
            pb["sample_size"] = int(ch_metrics.get("total_videos", pb.get("sample_size", 0)) or 0)
            pb["valid_sample_size"] = valid_samples
            pb["comparison_group_min_size"] = min_group
            pb["filtered_off_topic_count"] = dropped
            pb["eligible_for_prompt"] = eligible
            pb["learning_status"] = "ready" if eligible else "observe_only"
            pb["rule_ttl_days"] = RULE_TTL_DAYS
            pb["prompt_lessons"] = [r["rule"] for r in active_rules]
            pb["active_rules"] = active_rules
            pb["expires_at"] = active_rules[0]["expires_at"] if active_rules else ""

        state["enabled"] = bool(eligible and state.get("active_playbook"))
        saved = store._save_channel(state)
        active = saved.get("active_playbook") or {}
        summary[cid] = {
            "raw_samples": int(ch_metrics.get("total_videos", 0) or 0),
            "valid_samples": valid_samples,
            "comparison_group_min_size": min_group,
            "filtered_off_topic": dropped,
            "learning_status": "ready" if eligible else "observe_only",
            "mode": saved.get("mode"),
            "prompt_injection_enabled": bool(saved.get("enabled")),
            "active_rules_count": len(active.get("active_rules") or []),
            "expires_at": active.get("expires_at") or "",
        }
    return summary


def run_daily_learning_cycle(
    *,
    force_sync: bool = True,
    auto_approve: bool = False,
) -> dict[str, Any]:
    """Chạy 1 vòng tự học đầy đủ cho tất cả 6 kênh (đồng bộ :4000 → lọc chủ đề → Critic → đề xuất/áp dụng)."""
    sync_summary: dict[str, Any] = {}
    if force_sync:
        try:
            synced = sync_all_channels_metrics()
            sync_summary = {
                "synced_at": synced.get("synced_at"),
                "channels": list((synced.get("channels") or {}).keys()),
                "errors": synced.get("errors") or [],
            }
        except Exception as err:
            sync_summary = {"error": str(err)}

    store = SelfLearningStore()
    results: dict[str, Any] = {}
    for idx, cid in enumerate(HUB_TO_ANALYTICS_CHANNELS):
        if idx > 0:
            import time as _time
            _time.sleep(3)
        try:
            out = run_critic_for_channel(cid, store=store, auto_sync_if_missing=False)
            state = out["state"]
            # P0 #1: Hermes NEVER auto-approves Critic proposals (even if auto_approve flag is passed);
            # proposals remain in `pending_playbook` with status='proposed' awaiting operator approval.
            _ = auto_approve
            pb = state.get("pending_playbook") or state.get("active_playbook")
            results[cid] = {
                "status": "ok",
                "mode": state.get("mode"),
                "proposal_status": (state.get("pending_playbook") or {}).get("status", ""),
                "active_version": state.get("active_version"),
                "model": (pb or {}).get("model_used"),
                "lessons_count": len((pb or {}).get("prompt_lessons") or []),
                "warning": out.get("warning") or "",
            }
        except Exception as err:
            results[cid] = {"status": "error", "error": str(err)}
    return {"ran_at": _utc_now(), "sync": sync_summary, "channels": results}


def main() -> None:
    import argparse

    parser = argparse.ArgumentParser(description="Hermes-style AI Self-Learning Critic Runner")
    parser.add_argument("--sync", action="store_true", help="Đồng bộ số liệu từ Analytics API (:4000)")
    parser.add_argument("--channel", type=str, default="", help="Chạy Critic cho 1 kênh cụ thể")
    parser.add_argument("--run-all", action="store_true", help="Chạy Critic cho tất cả 6 kênh")
    args = parser.parse_args()

    if args.sync:
        res = sync_all_channels_metrics()
        print(f"✅ Đã đồng bộ {len(res.get('channels', {}))} kênh (lỗi: {len(res.get('errors', []))})")
    targets: list[str] = []
    if args.channel:
        targets = [args.channel]
    elif args.run_all:
        targets = list(HUB_TO_ANALYTICS_CHANNELS.keys())
    for cid in targets:
        try:
            out = run_critic_for_channel(cid, auto_sync_if_missing=not args.sync)
            pb = out["state"].get("pending_playbook") or out["state"].get("active_playbook") or {}
            print(f"🧠 [{cid}] OK | model={pb.get('model_used')} | mode={out['state'].get('mode')} | lessons={len(pb.get('prompt_lessons', []))}")
            if out.get("warning"):
                print(f"   ⚠️ {out['warning']}")
        except Exception as err:
            print(f"❌ [{cid}] Lỗi: {err}")


if __name__ == "__main__":
    main()
