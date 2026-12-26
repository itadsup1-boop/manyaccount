"""Cầu nối CLI an toàn cho Hermes Agent đọc lỗi/bài flop và đề xuất cải thiện Playbook.

Hermes Agent gọi script này bằng terminal tool để:
1. Xem báo cáo các bài làm không ổn (bị skip/fail trong quality_log.jsonl + Bottom flop từ Analytics :4000).
2. Xem Top video thắng đậm để đối chiếu rút kinh nghiệm.
3. Ghi bản đề xuất Playbook mới vào chế độ Bán tự động (chờ duyệt trên https://media.adsup.vn/learning).
"""

from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

PROJECT_ROOT = Path(__file__).resolve().parents[2]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from shared.core.metrics_collector import (
    HUB_TO_ANALYTICS_CHANNELS,
    load_synced_metrics,
    sync_all_channels_metrics,
)
from shared.core.self_learning_critic import (
    SelfLearningStore,
    _enrich_videos_with_recent_scripts,
    _filter_on_topic_videos,
    _load_recent_chatgpt_scripts,
    _normalize_critic_output,
)


def inspect_failures(days: int = 7, limit: int = 40) -> dict[str, Any]:
    """Đọc các bài bị skip/failed trong quality_log.jsonl trong N ngày gần nhất."""
    qlog = PROJECT_ROOT / "data" / "quality_log.jsonl"
    cutoff = (datetime.now(timezone.utc) - timedelta(days=max(1, days))).isoformat()
    reason_counts: Counter[str] = Counter()
    pipeline_counts: Counter[str] = Counter()
    samples: list[dict[str, Any]] = []

    if qlog.is_file():
        with qlog.open("r", encoding="utf-8", errors="replace") as handle:
            for line in handle:
                line = line.strip()
                if not line:
                    continue
                try:
                    obj = json.loads(line)
                except Exception:
                    continue
                ts = str(obj.get("ts") or "")
                if ts and ts < cutoff[:10]:
                    continue
                st = str(obj.get("st") or obj.get("status") or "").lower()
                if st not in {"skip", "failed"}:
                    continue
                pl = str(obj.get("pl") or obj.get("pipeline") or "unknown")
                reason = str(obj.get("reason") or obj.get("message") or obj.get("error_code") or "").strip()
                pipeline_counts[f"{pl}:{st}"] += 1
                if reason:
                    reason_counts[reason[:120]] += 1
                samples.append(
                    {
                        "ts": ts,
                        "pipeline": pl,
                        "source": str(obj.get("src") or ""),
                        "status": st,
                        "reason": reason[:200],
                        "item_id": str(obj.get("item_id") or "")[:140],
                    }
                )

    return {
        "days": days,
        "total_issues": len(samples),
        "by_pipeline_status": dict(pipeline_counts),
        "top_reasons": [{"reason": r, "count": c} for r, c in reason_counts.most_common(12)],
        "recent_samples": samples[-limit:],
    }


def inspect_recent_scripts(channel_id: str, limit: int = 8) -> dict[str, Any]:
    """Soi trực tiếp các kịch bản thật vừa sinh cho kênh và gắn cờ lỗi biên tập (nhạt/tả cảnh/liệt kê năm)."""
    import re

    recent = _load_recent_chatgpt_scripts(channel_id, limit=max(1, min(limit, 25)))
    audited: list[dict[str, Any]] = []
    flat_markers = (
        "màn sương", "khoảnh khắc", "diễn biến bất thường", "hành động bất thường",
        "du khách bất ngờ", "cần được xác minh", "cảnh vật", "người mặc áo",
    )
    for item in recent:
        hook = str(item.get("hook") or "")
        script = str(item.get("script_voice") or "")
        flags: list[str] = []
        low_hook = hook.lower()
        if any(m in low_hook for m in flat_markers):
            flags.append("hook_ta_canh_nhat")
        year_mentions = re.findall(r"\bnăm\s+(?:19|20)\d{2}\b", script.lower())
        if len(year_mentions) >= 4:
            flags.append(f"liet_ke_moc_nam({len(year_mentions)})")
        if script and len(script.split()) < 100:
            flags.append("script_ngan")
        audited.append(
            {
                "timestamp": item.get("timestamp"),
                "source_type": item.get("source_type"),
                "title_tiktok": item.get("title_tiktok"),
                "hook": hook,
                "script_preview": script[:320],
                "quality_score": item.get("quality_score"),
                "editorial_flags": flags,
            }
        )
    return {
        "channel_id": channel_id,
        "total_inspected": len(audited),
        "flagged_count": sum(1 for x in audited if x["editorial_flags"]),
        "scripts": audited,
    }


def inspect_channel_report(channel_id: str, *, sync: bool = False) -> dict[str, Any]:
    """Xuất báo cáo gọn (Top 5 thắng, Bottom 5 flop ĐÃ LỌC ĐÚNG CHỦ ĐỀ + kịch bản thật + A/B delta) cho 1 kênh."""
    if sync:
        sync_all_channels_metrics()
    synced = load_synced_metrics()
    ch = (synced.get("channels") or {}).get(channel_id)
    store = SelfLearningStore()
    state = store.get_channel(channel_id)
    if not ch:
        return {
            "error": f"Chưa có dữ liệu kênh '{channel_id}'. Các kênh hợp lệ: {list(HUB_TO_ANALYTICS_CHANNELS.keys())}"
        }

    all_videos = list(ch.get("videos") or [])
    if all_videos:
        clean_all, filtered_off_topic = _filter_on_topic_videos(channel_id, all_videos)
        ranked = sorted(
            clean_all,
            key=lambda v: (float(v.get("performance_score", 0) or 0), int(v.get("views", 0) or 0)),
            reverse=True,
        )
        top_5 = ranked[:5]
        bottom_5 = list(reversed(ranked[-5:])) if len(ranked) >= 5 else list(reversed(ranked))
    else:
        top_5, d1 = _filter_on_topic_videos(channel_id, list(ch.get("top_videos") or []))
        bottom_5, d2 = _filter_on_topic_videos(channel_id, list(ch.get("bottom_videos") or []))
        filtered_off_topic = d1 + d2
        top_5 = top_5[:5]
        bottom_5 = bottom_5[:5]

    top_5 = _enrich_videos_with_recent_scripts(channel_id, top_5)
    bottom_5 = _enrich_videos_with_recent_scripts(channel_id, bottom_5)

    engagement_pool = clean_all if all_videos else top_5
    top_5_engagement = sorted(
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
    )[:5]
    top_5_engagement = _enrich_videos_with_recent_scripts(channel_id, top_5_engagement)

    active_pb = state.get("active_playbook") or {}
    cur_views = float(ch.get("median_views", 0) or 0)
    cur_score = float(ch.get("median_score", 0) or 0)
    base_views = float(active_pb.get("baseline_median_views", 0) or 0)
    base_score = float(active_pb.get("baseline_median_score", 0) or 0)
    ab_delta = {
        "baseline_median_views": base_views,
        "current_median_views": cur_views,
        "views_delta": round(cur_views - base_views, 1),
        "baseline_median_score": base_score,
        "current_median_score": cur_score,
        "score_delta": round(cur_score - base_score, 2),
    }

    return {
        "channel_id": channel_id,
        "display_name": ch.get("display_name"),
        "total_videos": ch.get("total_videos"),
        "matched_videos": ch.get("matched_videos"),
        "filtered_off_topic_count": filtered_off_topic,
        "median_views": cur_views,
        "median_score": cur_score,
        "ab_performance_delta": ab_delta,
        "best_posting_hours": (ch.get("best_posting_hours") or [])[:5],
        "source_breakdown": ch.get("source_breakdown") or [],
        "top_5_winners": top_5,
        "top_5_engagement": top_5_engagement,
        "bottom_5_flops": bottom_5,
        "recent_scripts_sample": inspect_recent_scripts(channel_id, limit=5).get("scripts", []),
        "current_mode": state.get("mode"),
        "active_version": state.get("active_version"),
        "active_playbook": active_pb,
        "has_pending_playbook": bool(state.get("pending_playbook")),
    }


def propose_from_json(channel_id: str, json_payload: str) -> dict[str, Any]:
    """Nhận JSON Playbook do Hermes Agent rút kinh nghiệm và lưu vào hàng chờ duyệt."""
    raw = json.loads(json_payload)
    if not isinstance(raw, dict):
        raise ValueError("Payload phải là JSON object.")
    synced = load_synced_metrics()
    ch = (synced.get("channels") or {}).get(channel_id) or {"total_videos": 0, "median_views": 0, "median_score": 0}
    playbook = _normalize_critic_output(raw, channel_metrics=ch, model_used="hermes-agent", channel_id=channel_id)
    store = SelfLearningStore()
    updated = store.propose_playbook(channel_id, playbook)
    return {
        "status": "proposed",
        "channel_id": channel_id,
        "mode": updated.get("mode"),
        "active_version": updated.get("active_version"),
        "pending_version": (updated.get("pending_playbook") or {}).get("proposed_version"),
        "lessons_count": len(playbook.get("prompt_lessons") or []),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Hermes Bridge for Adsup Central Hub Self-Learning")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_fail = sub.add_parser("failures", help="Xem các bài bị skip/failed gần đây")
    p_fail.add_argument("--days", type=int, default=7)
    p_fail.add_argument("--limit", type=int, default=30)

    p_sync = sub.add_parser("sync", help="Đồng bộ số liệu 6 kênh từ http://127.0.0.1:4000")
    p_sync.add_argument("--timeframe", default="month")

    p_ch = sub.add_parser("channel", help="Xem báo cáo Top Win / Bottom Flop sạch chủ đề + kịch bản thật của 1 kênh")
    p_ch.add_argument("channel_id")
    p_ch.add_argument("--sync", action="store_true")

    p_scr = sub.add_parser("scripts", help="Soi trực tiếp các kịch bản thật vừa sinh và gắn cờ lỗi nhạt/tả cảnh")
    p_scr.add_argument("channel_id")
    p_scr.add_argument("--limit", type=int, default=8)

    p_prop = sub.add_parser("propose", help="Lưu Playbook đề xuất từ Hermes vào hàng chờ duyệt Web Hub")
    p_prop.add_argument("channel_id")
    p_prop.add_argument("--json", required=True, help="Chuỗi JSON chứa summary, do_rules, avoid_rules, winning_hooks, losing_examples, prompt_lessons")

    args = parser.parse_args()
    if args.cmd == "failures":
        print(json.dumps(inspect_failures(days=args.days, limit=args.limit), ensure_ascii=False, indent=2))
    elif args.cmd == "sync":
        res = sync_all_channels_metrics(timeframe=args.timeframe)
        print(json.dumps({"synced_at": res.get("synced_at"), "channels": list((res.get("channels") or {}).keys()), "errors": res.get("errors")}, ensure_ascii=False, indent=2))
    elif args.cmd == "channel":
        print(json.dumps(inspect_channel_report(args.channel_id, sync=args.sync), ensure_ascii=False, indent=2))
    elif args.cmd == "scripts":
        print(json.dumps(inspect_recent_scripts(args.channel_id, limit=args.limit), ensure_ascii=False, indent=2))
    elif args.cmd == "propose":
        print(json.dumps(propose_from_json(args.channel_id, args.json), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
