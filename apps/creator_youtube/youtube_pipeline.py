"""Autonomous YouTube Shorts pipeline: crawl last 6 months -> distribute evenly across all
selected channels (round-robin or broadcast) -> edit with each channel's Studio Edit Mode ->
upload to Google Drive & Google Sheet via shared FBNewsPipeline engine.
"""

from __future__ import annotations

import argparse
import json
import math
import os
import sys
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime
from typing import Any

APP_DIR = os.path.dirname(os.path.abspath(__file__))
PROJECT_ROOT = os.path.dirname(os.path.dirname(APP_DIR))
FB_APP_DIR = os.path.join(PROJECT_ROOT, "apps", "creator_facebook")
for _p in (PROJECT_ROOT, FB_APP_DIR):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from apps.creator_youtube.config import (
    TEMP_DIR,
    VN_TZ,
    claim_youtube_processing_slot,
    collect_processed_youtube_video_ids,
    count_completed_by_channel,
    is_youtube_video_processed,
    load_youtube_history,
    load_youtube_sources,
    record_youtube_history,
    release_youtube_processing_slot,
    resolve_available_channels_for_youtube,
    select_next_round_robin_channel,
    update_source_cursor,
)
from apps.creator_youtube.youtube_crawler import (
    cleanup_youtube_download_artifacts,
    crawl_youtube_shorts,
    download_youtube_short,
)
from shared.modules.whisper_transcriber import extract_transcript_from_media


def _resolve_target_channels(source: dict[str, Any]) -> list[str]:
    """Return concrete target channels for `source` (empty `target_channels` => all accessible channels)."""
    explicit = [str(c).strip().lstrip("@") for c in (source.get("target_channels") or []) if str(c).strip()]
    if explicit:
        return explicit
    owner = str(source.get("owner") or "admin").strip()
    is_admin = owner.lower() == "admin"
    return resolve_available_channels_for_youtube(owner_username=owner, is_admin=is_admin)


def _build_channel_source_dict(channel_id: str, yt_source: dict[str, Any], item: dict[str, Any]) -> dict[str, Any]:
    """Build a channel-configured source dict compatible with `FBNewsPipeline._process_one_video`."""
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

    raw_edit = str(yt_source.get("edit_mode") or "hook_then_original").strip()
    fb_edit_mode = "hook_then_original" if (not raw_edit or raw_edit.lower() == "auto") else raw_edit

    return {
        "id": str(yt_source.get("id") or f"yt_{channel_id}"),
        "source_type": "youtube",
        "source_name": str(yt_source.get("name") or item.get("channel_name") or "").strip(),
        "source_url": str(item.get("url") or yt_source.get("channel_url") or ""),
        "id_tiktok": channel_id,
        "target_channels": [channel_id],
        "sheet_type": "tong",
        "edit_mode": fb_edit_mode,
        "skip_topic_filter": bool(yt_source.get("skip_topic_filter", True)),
        "title_frame_path": intro_frame if os.path.exists(intro_frame) else "",
        "content_frame_path": content_frame if os.path.exists(content_frame) else "",
        "font_path": font_path,
        "extra_content": "",
        "hide_chrome": False,
        "is_telegram_bot": False,
    }


def resolve_auto_route_channel(
    item: dict[str, Any],
    target_channels: list[str],
    *,
    transcript: str = "",
    use_ai: bool = False,
    allow_single_target_bypass: bool = False,
) -> tuple[str, str, bool]:
    """Route a YouTube Short to the matching niche channel inside `target_channels`.

    A02: Topic fit is checked BEFORE channel selection (including single-target niche
    sources unless operator explicitly sets `allow_single_target_bypass=True`). Never
    silently dumps an off-topic item into `clean_targets[0]`.

    Returns `(chosen_channel, reason, should_skip)` using `shared.core.channels.router.route_vnego_video`.
    """
    clean_targets = [str(c).strip().lstrip("@") for c in (target_channels or []) if str(c).strip()]
    if not clean_targets:
        return "", "no_target_channels", True
    if len(clean_targets) == 1 and allow_single_target_bypass:
        return clean_targets[0], "single_target_operator_exception", False

    from shared.core.channels.router import route_vnego_video

    title = str(item.get("title") or "").strip()
    description = str(item.get("description") or "").strip()
    decision = route_vnego_video(
        title=title,
        description=description,
        transcript=transcript[:1200] if transcript else "",
        enabled_channels=clean_targets,
        use_ai=use_ai,
    )
    if decision.get("should_skip"):
        return "", str(decision.get("reason") or "skip_off_topic_or_ad"), True

    routed = str(decision.get("channel_id") or "").strip().lstrip("@")
    matched = next((c for c in clean_targets if c.lower() == routed.lower()), "")
    if not matched:
        return "", str(decision.get("reason") or "no_eligible_target_channel"), True
    reason = str(decision.get("reason") or decision.get("method") or "auto_route").strip()
    return matched, reason, False


def preview_youtube_source(source: dict[str, Any], *, max_items: int | None = None) -> dict[str, Any]:
    """Skip already-taken videos and preview the EXACT next `max_items` NEW Shorts & target channel assignment."""
    target_channels = _resolve_target_channels(source)
    dist_mode = str(source.get("distribution_mode") or "round_robin").strip().lower()
    lookback_days = int(source.get("lookback_days") or 0)
    desired_count = max(1, min(100, int(max_items or source.get("max_videos_per_run") or 10)))

    history = load_youtube_history()
    skip_ids = collect_processed_youtube_video_ids(
        distribution_mode=dist_mode,
        target_channels=target_channels,
        history=history,
    )

    crawl_res = crawl_youtube_shorts(
        str(source.get("channel_url") or ""),
        lookback_days=lookback_days,
        max_scan=max(80, len(skip_ids) + desired_count * 3 + 30),
        max_items=desired_count,
        min_duration_sec=int(source.get("min_duration_sec") or 5),
        max_duration_sec=int(source.get("max_duration_sec") or 180),
        skip_video_ids=skip_ids,
    )

    counts = dict(count_completed_by_channel(str(source.get("id") or ""), history=history))
    cursor = int(source.get("round_robin_cursor") or 0)

    preview_items: list[dict[str, Any]] = []
    ready_count = 0
    done_count = int(crawl_res.get("skipped_known_count") or 0)

    for item in crawl_res["items"]:
        vid = item["video_id"]
        route_reason = ""
        from shared.core.editorial.domestic_scope import evaluate_domestic_life_scope

        pre_scope = evaluate_domestic_life_scope(
            title=str(item.get("title") or ""),
            description=str(item.get("description") or ""),
            url=str(item.get("url") or ""),
            source_type="youtube",
            stage="pre_download",
        )
        if not pre_scope.passed:
            preview_items.append(
                {
                    **item,
                    "status": "scope_review" if pre_scope.decision == "REVIEW" else "scope_rejected",
                    "planned_channels": [],
                    "route_reason": pre_scope.reason,
                    "scope_decision": pre_scope.to_dict(),
                }
            )
            continue
        if dist_mode == "broadcast":
            pending_chs = [
                ch
                for ch in target_channels
                if not is_youtube_video_processed(vid, ch, distribution_mode="broadcast", history=history)
            ]
            if not pending_chs:
                status = "already_done"
                done_count += 1
                planned = list(target_channels)
            else:
                status = "ready"
                ready_count += 1
                planned = pending_chs
        elif dist_mode == "auto_route":
            if is_youtube_video_processed(vid, distribution_mode="auto_route", history=history):
                status = "already_done"
                done_count += 1
                prev_row = next(
                    (r for r in history if str(r.get("video_id") or "") == vid and r.get("status") == "done"),
                    None,
                )
                planned = [str(prev_row.get("target_channel") or "")] if prev_row else []
            else:
                chosen, route_reason, should_skip = resolve_auto_route_channel(
                    item, target_channels, use_ai=False
                )
                if should_skip:
                    status = "skip_ad"
                    planned = []
                else:
                    status = "ready"
                    ready_count += 1
                    planned = [chosen] if chosen else []
        else:
            if is_youtube_video_processed(vid, distribution_mode="round_robin", history=history):
                status = "already_done"
                done_count += 1
                prev_row = next(
                    (r for r in history if str(r.get("video_id") or "") == vid and r.get("status") == "done"),
                    None,
                )
                planned = [str(prev_row.get("target_channel") or "")] if prev_row else []
            else:
                status = "ready"
                ready_count += 1
                chosen, cursor = select_next_round_robin_channel(target_channels, cursor, counts)
                if chosen:
                    counts[chosen.lower()] = counts.get(chosen.lower(), 0) + 1
                    planned = [chosen]
                else:
                    planned = []

        preview_row = {
            **item,
            "status": status,
            "planned_channels": [c for c in planned if c],
        }
        if route_reason:
            preview_row["route_reason"] = route_reason
        preview_items.append(preview_row)

    return {
        "source_id": source.get("id"),
        "channel_name": crawl_res["channel_name"],
        "shorts_url": crawl_res["shorts_url"],
        "lookback_days": lookback_days,
        "requested_count": desired_count,
        "distribution_mode": dist_mode,
        "target_channels": target_channels,
        "scanned_total": crawl_res["scanned_total"],
        "found_in_window": len(preview_items),
        "ready_count": ready_count,
        "already_done_count": done_count,
        "items": preview_items,
    }


def plan_balanced_source_quotas(
    source_configs: list[dict[str, Any]],
    *,
    total_limit: int | None = None,
) -> tuple[int, dict[str, int], dict[str, int]]:
    """Compute `(total_goal, fair_shares, hard_caps)` for 1 or more selected YouTube sources.

    - When `total_limit` is provided (e.g. user selects 2 sources and asks for 20 total videos):
      - `total_goal` is `total_limit` (clamped 1..200).
      - `fair_shares` divides `total_goal` as evenly as possible (e.g. 10 & 10, or 7, 7, 6).
      - `hard_caps` is set to `total_goal` per source so if one source runs out of fresh Shorts,
        remaining selected sources seamlessly fill the remaining slots while the balanced picker
        keeps them strictly equal whenever multiple sources have items left.
    - When `total_limit` is omitted:
      - Each source uses its own `max_videos_per_run` as both fair share and hard cap,
        and `total_goal` is the sum across selected sources.
    """
    if not source_configs:
        return 0, {}, {}

    if total_limit is not None and int(total_limit) > 0:
        goal = max(1, min(200, int(total_limit)))
        count = len(source_configs)
        base_q, rem = divmod(goal, count)
        fair_shares: dict[str, int] = {}
        hard_caps: dict[str, int] = {}
        for idx, src in enumerate(source_configs):
            sid = str(src.get("id") or f"src_{idx}")
            fair_shares[sid] = base_q + (1 if idx < rem else 0)
            hard_caps[sid] = goal
        return goal, fair_shares, hard_caps

    fair_shares = {}
    hard_caps = {}
    for idx, src in enumerate(source_configs):
        sid = str(src.get("id") or f"src_{idx}")
        cap = max(1, min(200, int(src.get("max_videos_per_run") or 10)))
        fair_shares[sid] = cap
        hard_caps[sid] = cap
    return sum(hard_caps.values()), fair_shares, hard_caps


def pick_next_balanced_source(
    source_order: list[str],
    queues: dict[str, list[dict[str, Any]]],
    success_counts: dict[str, int],
    hard_caps: dict[str, int],
    turn_cursor: int = 0,
) -> tuple[str | None, int]:
    """Select the next eligible source with the fewest completed videos so far (tie-broken round-robin).

    Guarantees:
    - Strictly interleaves across selected sources (S1 -> S2 -> S3 -> S1 -> S2 -> ...).
    - If a video from S1 fails/skips, S1's count stays lower so it automatically catches back up.
    - If one source runs out of new videos, remaining sources seamlessly continue until `total_goal`.
    """
    if not source_order:
        return None, 0
    eligible = [
        sid
        for sid in source_order
        if queues.get(sid) and success_counts.get(sid, 0) < hard_caps.get(sid, 10**9)
    ]
    if not eligible:
        return None, turn_cursor

    eligible_set = set(eligible)
    min_success = min(success_counts.get(sid, 0) for sid in eligible)
    n = len(source_order)
    start = turn_cursor % n
    for offset in range(n):
        idx = (start + offset) % n
        sid = source_order[idx]
        if sid in eligible_set and success_counts.get(sid, 0) == min_success:
            return sid, (idx + 1) % n
    return None, turn_cursor


def interleave_source_batches(
    source_items_by_id: dict[str, list[dict[str, Any]]],
    source_order: list[str],
    *,
    total_limit: int | None = None,
    per_source_caps: dict[str, int] | None = None,
) -> list[tuple[str, dict[str, Any]]]:
    """Build a balanced, round-robin interleaved list of `(source_id, item)` across selected sources.

    Deduplicates `video_id` across sources and spills over unused quota automatically when a source
    has fewer items remaining than its equal share.
    """
    if not source_order:
        return []
    queues = {sid: list(source_items_by_id.get(sid) or []) for sid in source_order}
    if per_source_caps is not None:
        hard_caps = {sid: max(0, int(per_source_caps.get(sid, 0))) for sid in source_order}
        goal = (
            max(0, int(total_limit))
            if total_limit is not None and int(total_limit) > 0
            else sum(hard_caps.values())
        )
    elif total_limit is not None and int(total_limit) > 0:
        goal = max(1, int(total_limit))
        hard_caps = {sid: goal for sid in source_order}
    else:
        hard_caps = {sid: len(queues[sid]) for sid in source_order}
        goal = sum(hard_caps.values())

    success_counts = {sid: 0 for sid in source_order}
    seen_vids: set[str] = set()
    cursor = 0
    result: list[tuple[str, dict[str, Any]]] = []

    while len(result) < goal:
        sid, cursor = pick_next_balanced_source(source_order, queues, success_counts, hard_caps, cursor)
        if sid is None:
            break
        item = queues[sid].pop(0)
        vid = str(item.get("video_id") or "").strip()
        if vid:
            if vid in seen_vids:
                continue
            seen_vids.add(vid)
        result.append((sid, item))
        success_counts[sid] = success_counts.get(sid, 0) + 1

    return result


def run_youtube_once(
    *,
    source_id: str | None = None,
    source_ids: list[str] | None = None,
    owner_username: str | None = None,
    limit_override: int | None = None,
    target_channels_override: list[str] | None = None,
    distribution_mode_override: str | None = None,
) -> dict[str, Any]:
    """Run one balanced multi-source cycle: crawl selected sources in parallel -> skip old videos ->
    interleave evenly across selected sources -> distribute across target channels -> render & upload.
    """
    all_sources = load_youtube_sources()

    explicit_ids: list[str] = []
    for raw_sid in [*(source_ids or []), *([source_id] if source_id else [])]:
        clean_sid = str(raw_sid or "").strip()
        if clean_sid and clean_sid not in explicit_ids:
            explicit_ids.append(clean_sid)

    if explicit_ids:
        by_id = {str(s.get("id")): s for s in all_sources}
        selected_sources = [
            by_id[eid]
            for eid in explicit_ids
            if eid in by_id
            and (not owner_username or str(by_id[eid].get("owner") or "admin").lower() == owner_username.lower())
        ]
    else:
        selected_sources = [
            s
            for s in all_sources
            if s.get("is_active", True)
            and (not owner_username or str(s.get("owner") or "admin").lower() == owner_username.lower())
        ]

    print("=" * 70, flush=True)
    print(f"🎬 [YOUTUBE SHORTS] BẮT ĐẦU QUÉT ({datetime.now(VN_TZ).strftime('%H:%M %d/%m/%Y')})", flush=True)
    print(f"   📺 Tổng nguồn đang chạy: {len(selected_sources)}", flush=True)
    if selected_sources:
        print(
            f"   📋 Nguồn đã chọn: {', '.join(str(s.get('name') or s.get('id')) for s in selected_sources)}",
            flush=True,
        )
    print("=" * 70, flush=True)

    if not selected_sources:
        print("ℹ️ Không có nguồn YouTube Shorts nào phù hợp để chạy.", flush=True)
        return {"sources": 0, "found": 0, "processed": 0, "success": 0, "skipped": 0, "failed": 0, "by_source": {}}

    history = load_youtube_history()
    source_plans: list[dict[str, Any]] = []
    for src in selected_sources:
        sid = str(src.get("id") or "")
        sname = str(src.get("name") or src.get("channel_url") or "YouTube")
        dist_mode = (
            str(distribution_mode_override).strip().lower()
            if distribution_mode_override in {"round_robin", "broadcast", "auto_route"}
            else str(src.get("distribution_mode") or "round_robin").strip().lower()
        )
        lookback_days = int(src.get("lookback_days") or 0)
        if target_channels_override is not None:
            if len(target_channels_override) == 0:
                owner = str(src.get("owner") or "admin").strip()
                target_channels = resolve_available_channels_for_youtube(
                    owner_username=owner, is_admin=(owner.lower() == "admin")
                )
            else:
                target_channels = [str(c).strip().lstrip("@") for c in target_channels_override if str(c).strip()]
        else:
            target_channels = _resolve_target_channels(src)

        if not target_channels:
            print(f"⚠️ [{sname}] Chưa có kênh đích nào để phân phối → bỏ qua.", flush=True)
            continue

        skip_ids = collect_processed_youtube_video_ids(
            distribution_mode=dist_mode,
            target_channels=target_channels,
            history=history,
        )
        source_plans.append(
            {
                "sid": sid,
                "sname": sname,
                "src": src,
                "dist_mode": dist_mode,
                "lookback_days": lookback_days,
                "target_channels": target_channels,
                "skip_ids": skip_ids,
            }
        )

    if not source_plans:
        print("ℹ️ Các nguồn đã chọn chưa có kênh đích nào để phân phối.", flush=True)
        return {"sources": 0, "found": 0, "processed": 0, "success": 0, "skipped": 0, "failed": 0, "by_source": {}}

    total_goal, fair_shares, hard_caps = plan_balanced_source_quotas(
        [p["src"] for p in source_plans],
        total_limit=limit_override,
    )
    source_order = [p["sid"] for p in source_plans]
    plan_by_id = {p["sid"]: p for p in source_plans}
    is_multi_source = len(source_plans) > 1

    if is_multi_source:
        per_src_desc = " + ".join(f"{plan_by_id[sid]['sname']} (~{fair_shares[sid]})" for sid in source_order)
        print(
            f"⚡ [CHẠY ĐỒNG THỜI {len(source_plans)} NGUỒN] Quét song song & lấy xen kẽ đều: {per_src_desc}",
            flush=True,
        )
        print(
            f"🎯 Mục tiêu tổng lượt này: {total_goal} video MỚI (tự bỏ qua bài cũ & tự bù nếu 1 nguồn hết bài mới)",
            flush=True,
        )

    # Phase 1: Crawl all selected sources concurrently so multi-source scan finishes in 1 pass
    crawled_by_sid: dict[str, dict[str, Any]] = {}
    crawl_errors: dict[str, str] = {}

    def _crawl_one_source(plan: dict[str, Any]) -> tuple[str, dict[str, Any]]:
        sid = plan["sid"]
        src = plan["src"]
        fair_q = max(1, fair_shares.get(sid, 10))
        buffer_extra = max(4, min(16, math.ceil(fair_q / 3)))
        if is_multi_source and limit_override is not None and limit_override > 0:
            # Crawl enough buffer to both cover failures AND spill over if another source has fewer new Shorts
            crawl_max_items = min(200, max(fair_q + buffer_extra, min(total_goal + 4, fair_q * 2)))
        else:
            crawl_max_items = min(200, fair_q + buffer_extra)

        crawl_res = crawl_youtube_shorts(
            str(src.get("channel_url") or ""),
            lookback_days=plan["lookback_days"],
            max_scan=max(120, len(plan["skip_ids"]) + crawl_max_items * 3 + 40),
            max_items=crawl_max_items,
            min_duration_sec=int(src.get("min_duration_sec") or 5),
            max_duration_sec=int(src.get("max_duration_sec") or 180),
            skip_video_ids=plan["skip_ids"],
            verbose=(not is_multi_source),
        )
        return sid, crawl_res

    for plan in source_plans:
        target_channels = plan["target_channels"]
        dist_mode = plan["dist_mode"]
        lookback_days = plan["lookback_days"]
        if len(target_channels) == 1:
            dist_label = f"Riêng kênh @{target_channels[0]}"
        elif dist_mode == "auto_route":
            dist_label = f"Tự chia theo đúng chủ đề kênh ({len(target_channels)} kênh)"
        elif dist_mode == "round_robin":
            dist_label = f"Trộn đều luân phiên ({len(target_channels)} kênh)"
        else:
            dist_label = f"Up song song lên cả {len(target_channels)} kênh"
        window_txt = (
            f"trong {lookback_days} ngày gần nhất"
            if lookback_days > 0
            else "không giới hạn ngày (thuần theo số lượng)"
        )
        print(f"\n📺 [{plan['sname']}] {plan['src'].get('channel_url')}", flush=True)
        print(f"   🎯 Phân phối: {dist_label} → {', '.join(target_channels)}", flush=True)
        print(
            f"   🔢 Dự kiến lấy đều: ~{fair_shares[plan['sid']]} bài MỚI ({window_txt}) | "
            f"Đã bỏ qua sẵn: {len(plan['skip_ids'])} bài cũ | Edit: {plan['src'].get('edit_mode', 'hook_then_original')}",
            flush=True,
        )

    if is_multi_source:
        print(f"\n🔎 Đang quét song song {len(source_plans)} kênh YouTube Shorts cùng lúc...", flush=True)
        with ThreadPoolExecutor(max_workers=min(4, len(source_plans))) as pool:
            future_map = {pool.submit(_crawl_one_source, p): p for p in source_plans}
            for fut in as_completed(future_map):
                plan = future_map[fut]
                sid = plan["sid"]
                try:
                    _, res = fut.result()
                    crawled_by_sid[sid] = res
                    print(
                        f"   ✅ [{plan['sname']}] Sẵn sàng {len(res['items'])} Shorts MỚI "
                        f"(đã bỏ qua {int(res.get('skipped_known_count') or 0)} bài cũ, quét {res['scanned_total']} mục).",
                        flush=True,
                    )
                except Exception as err:
                    crawl_errors[sid] = str(err)
                    print(f"   ❌ [{plan['sname']}] Lỗi quét kênh YouTube: {err}", flush=True)
    else:
        only_plan = source_plans[0]
        try:
            _, res = _crawl_one_source(only_plan)
            crawled_by_sid[only_plan["sid"]] = res
            print(
                f"   📦 Sẵn sàng {len(res['items'])} Shorts MỚI tiếp theo "
                f"(đã bỏ qua {int(res.get('skipped_known_count') or 0)} video cũ trên kênh, tổng quét {res['scanned_total']} mục).",
                flush=True,
            )
        except Exception as err:
            crawl_errors[only_plan["sid"]] = str(err)
            print(f"   ❌ Lỗi quét kênh YouTube {only_plan['sname']}: {err}", flush=True)

    stats: dict[str, Any] = {
        "sources": len(source_plans),
        "found": sum(len(crawled_by_sid.get(sid, {}).get("items") or []) for sid in source_order),
        "processed": 0,
        "success": 0,
        "skipped": 0,
        "failed": len(crawl_errors),
        "by_source": {sid: 0 for sid in source_order},
    }

    queues: dict[str, list[dict[str, Any]]] = {
        sid: list(crawled_by_sid.get(sid, {}).get("items") or [])
        for sid in source_order
    }
    if not any(queues.values()):
        print("\nℹ️ Không tìm thấy video Shorts MỚI nào ở các nguồn đã chọn.", flush=True)
        return stats

    from apps.creator_facebook.fb_pipeline import FBNewsPipeline

    fb_engine = FBNewsPipeline()
    dl_dir = os.path.join(TEMP_DIR, "downloads", f"worker_{os.getpid()}")
    os.makedirs(dl_dir, exist_ok=True)

    source_cursors = {
        sid: int(plan_by_id[sid]["src"].get("round_robin_cursor") or 0)
        for sid in source_order
    }
    src_success_videos = {sid: 0 for sid in source_order}
    batch_seen_video_ids: set[str] = set()
    total_success_videos = 0
    source_turn_cursor = 0

    # Phase 2: Cross-process lease-coordinated rendering (safe for multi-worker parallel sources!)
    try:
        while total_success_videos < total_goal:
            sid, source_turn_cursor = pick_next_balanced_source(
                source_order,
                queues,
                src_success_videos,
                hard_caps,
                source_turn_cursor,
            )
            if sid is None:
                break

            plan = plan_by_id[sid]
            src = plan["src"]
            sname = plan["sname"]
            dist_mode = plan["dist_mode"]
            target_channels = plan["target_channels"]
            item = queues[sid].pop(0)
            vid = str(item.get("video_id") or "").strip()
            title = str(item.get("title") or "")

            if vid and vid in batch_seen_video_ids:
                stats["skipped"] += 1
                continue
            if vid:
                batch_seen_video_ids.add(vid)

            # P0 Mandatory Domestic Life Scope Gate (Pre-Download) — runs for ALL dist modes,
            # single-channel sources, skip_topic_filter=True, and keep_all!
            from shared.core.editorial.domestic_scope import evaluate_domestic_life_scope

            pre_scope = evaluate_domestic_life_scope(
                title=title,
                description=str(item.get("description") or ""),
                url=str(item.get("url") or ""),
                source_type="youtube",
                stage="pre_download",
            )
            # Pre-download: block REJECT & ambiguous policy/legal cues immediately; defer sparse
            # short-title-only items until Whisper + OCR finish, then enforce strict REJECT+REVIEW pre-render!
            if (not pre_scope.passed) and (
                pre_scope.decision == "REJECT"
                or pre_scope.primary_category != "insufficient_evidence"
            ):
                stats["skipped"] += 1
                record_youtube_history(
                    {
                        "source_id": sid,
                        "source_name": sname,
                        "video_id": vid,
                        "url": item["url"],
                        "title": title,
                        "upload_date": item.get("upload_date", ""),
                        "duration": item.get("duration", 0),
                        "thumbnail": item.get("thumbnail", ""),
                        "target_channel": "",
                        "status": "scope_review" if pre_scope.decision == "REVIEW" else "scope_rejected",
                        "note": pre_scope.reason,
                        "scope_decision": pre_scope.to_dict(),
                    }
                )
                print(
                    f"   ⛔ [{vid}] P0 Phạm vi đời sống ({pre_scope.decision}): {pre_scope.reason}",
                    flush=True,
                )
                continue

            preferred_channel = ""
            route_reason = ""
            if dist_mode == "auto_route":
                preferred_channel, route_reason, should_skip = resolve_auto_route_channel(
                    item,
                    target_channels,
                    use_ai=False,
                )
                if should_skip:
                    stats["skipped"] += 1
                    record_youtube_history(
                        {
                            "source_id": sid,
                            "source_name": sname,
                            "video_id": vid,
                            "url": item["url"],
                            "title": title,
                            "upload_date": item.get("upload_date", ""),
                            "duration": item.get("duration", 0),
                            "thumbnail": item.get("thumbnail", ""),
                            "target_channel": "",
                            "status": "skip",
                            "note": f"Auto-Route bỏ qua: {route_reason}",
                        }
                    )
                    print(f"   ⏭️ [{vid}] Bỏ qua (PR/Quảng cáo · {route_reason}): {title[:65]}", flush=True)
                    continue

            claim_status, channels_for_item, next_cursor = claim_youtube_processing_slot(
                source_id=sid,
                video_id=vid,
                target_channels=target_channels,
                distribution_mode=dist_mode,
                cursor=source_cursors[sid],
                use_global_counts=True,
                preferred_channel=preferred_channel,
            )
            if claim_status == "duplicate":
                stats["skipped"] += 1
                continue
            if claim_status != "claimed" or not channels_for_item:
                continue
            if dist_mode == "round_robin":
                source_cursors[sid] = next_cursor

            dl: dict[str, Any] | None = None
            try:
                src_tag = f"[Nguồn: {sname} · bài #{src_success_videos[sid] + 1}] " if is_multi_source else ""
                route_note = f" (🧭 Auto-Route: {route_reason})" if dist_mode == "auto_route" and route_reason else ""
                print(
                    f"\n   ▶️ [{total_success_videos + 1}/{total_goal}] {src_tag}[{vid}] ({item.get('upload_date') or 'N/A'}, {item.get('duration')}s) {title[:75]}"
                    f"\n      ↳ Gửi tới kênh: {', '.join(channels_for_item)}{route_note}",
                    flush=True,
                )

                dl = download_youtube_short(item, dl_dir)
                if not dl:
                    stats["failed"] += 1
                    for ch in channels_for_item:
                        record_youtube_history(
                            {
                                "source_id": sid,
                                "source_name": sname,
                                "video_id": vid,
                                "url": item["url"],
                                "title": title,
                                "upload_date": item.get("upload_date", ""),
                                "duration": item.get("duration", 0),
                                "thumbnail": item.get("thumbnail", ""),
                                "target_channel": ch,
                                "status": "failed",
                                "note": "Không tải được video qua yt-dlp hoặc YTSave",
                            }
                        )
                    continue

                # Extract Whisper transcript ONCE and reuse across all target channels (huge speed win in broadcast!)
                print("      🎙️ Bóc tách lời thoại Whisper...", flush=True)
                shared_transcript = extract_transcript_from_media(dl["path"], model_name="base", language="vi") or ""

                # P0 Mandatory Domestic Life Scope Gate (Post-Whisper / Pre-Render) — catches hidden blocked
                # content inside original audio or on-screen text EVEN in round_robin / broadcast / keep_all!
                post_scope = evaluate_domestic_life_scope(
                    title=title,
                    description=str(item.get("description") or ""),
                    transcript=shared_transcript,
                    ocr_text=str(item.get("ocr_text") or ""),
                    url=str(item.get("url") or ""),
                    source_type="youtube",
                    stage="pre_render",
                )
                if not post_scope.passed:
                    stats["skipped"] += 1
                    record_youtube_history(
                        {
                            "source_id": sid,
                            "source_name": sname,
                            "video_id": vid,
                            "url": item["url"],
                            "title": title,
                            "upload_date": item.get("upload_date", ""),
                            "duration": item.get("duration", 0),
                            "thumbnail": item.get("thumbnail", ""),
                            "target_channel": "",
                            "status": "scope_review" if post_scope.decision == "REVIEW" else "scope_rejected",
                            "note": post_scope.reason,
                            "scope_decision": post_scope.to_dict(),
                        }
                    )
                    print(
                        f"   ⛔ [{vid}] P0 Phạm vi đời sống sau Whisper ({post_scope.decision}): {post_scope.reason}",
                        flush=True,
                    )
                    continue

                # A02 post-Whisper topic re-check: catch vague-titled clips whose spoken transcript is off-topic
                if dist_mode == "auto_route" and shared_transcript.strip():
                    recheck_item = {
                        **item,
                        "description": f"{item.get('description', '')}\n{shared_transcript}".strip(),
                    }
                    recheck_ch, recheck_reason, recheck_skip = resolve_auto_route_channel(
                        recheck_item,
                        target_channels,
                        use_ai=False,
                    )
                    if recheck_skip or not recheck_ch:
                        stats["skipped"] += 1
                        record_youtube_history(
                            {
                                "source_id": sid,
                                "source_name": sname,
                                "video_id": vid,
                                "url": item["url"],
                                "title": title,
                                "upload_date": item.get("upload_date", ""),
                                "duration": item.get("duration", 0),
                                "thumbnail": item.get("thumbnail", ""),
                                "target_channel": "",
                                "status": "skip",
                                "note": f"Auto-Route post-Whisper bỏ qua: {recheck_reason}",
                            }
                        )
                        print(
                            f"   ⏭️ [{vid}] Bỏ qua sau Whisper ({recheck_reason}): {title[:65]}",
                            flush=True,
                        )
                        continue
                    if recheck_ch not in channels_for_item:
                        print(
                            f"      🧭 [Post-Whisper] Điều chỉnh kênh {channels_for_item} → [{recheck_ch}] ({recheck_reason})",
                            flush=True,
                        )
                        channels_for_item = [recheck_ch]

                video_rendered_ok = False

                for target_ch in channels_for_item:
                    source_dict = _build_channel_source_dict(target_ch, src, item)
                    video_payload = {
                        "video_id": vid,
                        "url": item["url"],
                        "caption": f"{title}\n{item.get('description', '')}".strip(),
                        "pre_downloaded": dl,
                        "pre_transcript": shared_transcript,
                        "source_platform": "youtube",
                        "allow_cross_channel_broadcast": (dist_mode == "broadcast"),
                        "_caller_owns_download": True,
                    }
                    captured: dict[str, Any] = {}

                    def _on_success(drive_link: str, final_path: str, sheet_row: Any) -> None:
                        captured["drive_link"] = drive_link
                        captured["final_path"] = final_path
                        captured["sheet_row"] = sheet_row

                    stats["processed"] += 1
                    print(f"      🎬 Đang dựng cho kênh @{target_ch}...", flush=True)
                    res = fb_engine._process_one_video(
                        video=video_payload,
                        source=source_dict,
                        on_success=_on_success,
                    )
                    if res is True or res == "done":
                        stats["success"] += 1
                        video_rendered_ok = True
                        record_youtube_history(
                            {
                                "source_id": sid,
                                "source_name": sname,
                                "video_id": vid,
                                "url": item["url"],
                                "title": title,
                                "upload_date": item.get("upload_date", ""),
                                "duration": item.get("duration", 0),
                                "thumbnail": item.get("thumbnail", ""),
                                "target_channel": target_ch,
                                "status": "done",
                                "drive_link": captured.get("drive_link", ""),
                                "sheet_row": captured.get("sheet_row"),
                            }
                        )
                        print(
                            f"      ✅ [YOUTUBE HOÀN TẤT · {sname} → @{target_ch}] "
                            f"Sheet #{captured.get('sheet_row')} | {captured.get('drive_link')}",
                            flush=True,
                        )
                    elif res in ("duplicate", "skip"):
                        stats["skipped"] += 1
                        record_youtube_history(
                            {
                                "source_id": sid,
                                "source_name": sname,
                                "video_id": vid,
                                "url": item["url"],
                                "title": title,
                                "upload_date": item.get("upload_date", ""),
                                "duration": item.get("duration", 0),
                                "thumbnail": item.get("thumbnail", ""),
                                "target_channel": target_ch,
                                "status": str(res),
                            }
                        )
                    else:
                        stats["failed"] += 1
                        record_youtube_history(
                            {
                                "source_id": sid,
                                "source_name": sname,
                                "video_id": vid,
                                "url": item["url"],
                                "title": title,
                                "upload_date": item.get("upload_date", ""),
                                "duration": item.get("duration", 0),
                                "thumbnail": item.get("thumbnail", ""),
                                "target_channel": target_ch,
                                "status": "failed",
                                "note": f"Pipeline trả về {res}",
                            }
                        )

                if video_rendered_ok:
                    src_success_videos[sid] += 1
                    total_success_videos += 1
                if dist_mode == "round_robin":
                    update_source_cursor(sid, source_cursors[sid])
            finally:
                release_youtube_processing_slot(
                    video_id=vid,
                    channels=channels_for_item,
                    distribution_mode=dist_mode,
                )
                cleanup_youtube_download_artifacts(dl_dir, vid)
    finally:
        try:
            if os.path.isdir(dl_dir) and not os.listdir(dl_dir):
                os.rmdir(dl_dir)
        except OSError:
            pass

    stats["by_source"] = dict(src_success_videos)
    print("\n" + "=" * 70, flush=True)
    print(
        f"🏁 [YOUTUBE SHORTS] KẾT THÚC LƯỢT | Tìm thấy: {stats['found']} | "
        f"Thành công: {stats['success']} | Bỏ qua: {stats['skipped']} | Lỗi: {stats['failed']}",
        flush=True,
    )
    if is_multi_source:
        summary_parts = [f"{plan_by_id[sid]['sname']}: {src_success_videos[sid]} bài" for sid in source_order]
        print(f"   📊 Phân bổ đều theo nguồn: {' | '.join(summary_parts)}", flush=True)
    print("=" * 70, flush=True)
    return stats


def main() -> None:
    parser = argparse.ArgumentParser(description="YouTube Shorts multi-channel pipeline")
    parser.add_argument("--once", action="store_true", help="Run a single scan & render cycle")
    parser.add_argument("--loop", action="store_true", help="Run continuously on interval")
    parser.add_argument("--interval", type=int, default=60, help="Loop interval in minutes")
    parser.add_argument("--source-id", type=str, default="", help="Only run a specific source ID")
    parser.add_argument(
        "--source-ids",
        type=str,
        default="",
        help="Comma-separated list of source IDs to crawl concurrently and interleave evenly",
    )
    parser.add_argument("--owner", type=str, default="", help="Only run sources owned by username")
    parser.add_argument("--limit", type=int, default=0, help="Override total number of NEW videos to process per run")
    parser.add_argument(
        "--channels",
        type=str,
        default="",
        help="Override target channels (comma-separated, or 'ALL' for all channels)",
    )
    parser.add_argument(
        "--mode",
        type=str,
        default="",
        help="Override distribution mode ('round_robin', 'broadcast', or 'auto_route')",
    )
    args = parser.parse_args()

    sid = args.source_id.strip() or None
    sids = [s.strip() for s in str(args.source_ids or "").split(",") if s.strip()] or None
    owner = args.owner.strip() or None
    limit_ov = int(args.limit) if args.limit and args.limit > 0 else None
    raw_ch = str(args.channels or "").strip()
    channels_ov: list[str] | None = None
    if raw_ch:
        if raw_ch.upper() == "ALL":
            channels_ov = []
        else:
            channels_ov = [c.strip().lstrip("@") for c in raw_ch.split(",") if c.strip()]
    mode_ov = str(args.mode or "").strip().lower() or None

    if args.loop and not args.once:
        interval_min = max(10, min(720, int(args.interval or 60)))
        while True:
            try:
                run_youtube_once(
                    source_id=sid,
                    source_ids=sids,
                    owner_username=owner,
                    limit_override=limit_ov,
                    target_channels_override=channels_ov,
                    distribution_mode_override=mode_ov,
                )
            except Exception as exc:
                print(f"❌ [YOUTUBE SHORTS] Lỗi không mong muốn: {exc}", flush=True)
            print(f"⏳ Chờ {interval_min} phút trước lượt quét tiếp theo...", flush=True)
            time.sleep(interval_min * 60)
    else:
        run_youtube_once(
            source_id=sid,
            source_ids=sids,
            owner_username=owner,
            limit_override=limit_ov,
            target_channels_override=channels_ov,
            distribution_mode_override=mode_ov,
        )


if __name__ == "__main__":
    main()
