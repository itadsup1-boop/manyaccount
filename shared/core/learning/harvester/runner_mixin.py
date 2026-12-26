"""Harvest execution mixin (TikTok channel, single URL, RSS/Trends source, full channel)."""

from __future__ import annotations

import re
import urllib.parse
from datetime import datetime, timezone
from typing import Any, Mapping

from shared.core.learning.harvester.constants import *  # noqa: F401, F403
from shared.core.learning.harvester.extractors import (
    extract_article_text_from_html,
    parse_rss_feed,
)
from shared.core.learning.harvester.scout import (
    _canonicalize_url,
    _extract_tiktok_handle,
    _is_on_topic_for_channel,
    evaluate_competitor_market_fit,
    is_tiktok_channel_url,
    is_tiktok_video_url,
    is_youtube_url,
    rank_competitor_videos,
)
from shared.core.learning.knowledge_vault import GLOBAL_CHANNEL_ID, _clean_channel_id, _utc_now


class KnowledgeHarvesterRunnerMixin:
    def harvest_tiktok_channel(
        self,
        *,
        channel_id: str,
        channel_url: str,
        max_items: int = 2,
        source_label: str = "",
        source_id: int | None = None,
        source_meta: Mapping[str, Any] | None = None,
        daily_cap: int = DEFAULT_MAX_DAILY_ENTRIES_PER_CHANNEL,
        check_market_fit: bool = True,
    ) -> dict[str, Any]:
        """Quét top video đột biến (viral_score tương đối theo median kênh) của đối thủ đúng thị trường VN & đúng ngành."""
        cid = _clean_channel_id(channel_id)
        clean_channel_url = _canonicalize_url(channel_url)
        handle = _extract_tiktok_handle(clean_channel_url) or "tiktok_competitor"
        limit = max(1, min(6, int(max_items or 2)))

        # P3 #16: Check source-level market/country/language/exclude policy before scanning
        if check_market_fit and source_meta:
            src_fit = evaluate_competitor_market_fit(
                channel_id=cid,
                url=clean_channel_url,
                source_meta=source_meta,
                check_topic=True,
            )
            if not src_fit["passed"]:
                return {
                    "status": "skipped_market_filter",
                    "filter_reason": src_fit["reason"],
                    "filter_detail": src_fit["detail"],
                    "source_kind": "tiktok_channel",
                    "channel_id": cid,
                    "url": clean_channel_url,
                    "title": f"Kênh TikTok @{handle} (bị lọc thị trường/ngành)",
                    "processed_items": 0,
                    "created": 0,
                    "reinforced": 0,
                    "skipped_duplicate": 0,
                    "skipped_market_filter": 1,
                    "studied_titles": [],
                    "errors": [],
                }

        candidates = self._tiktok_posts_fn(clean_channel_url, max(12, limit * 6))
        if not candidates:
            raise ValueError(
                f"Không quét được video từ kênh TikTok @{handle} "
                "(kiểm tra lại username hoặc RapidAPI key trong config/rapid_api.json)."
            )

        # P3 #15: Rank by channel-relative viral_score (normalized by channel median, video age & engagement)
        ranked = rank_competitor_videos(candidates)

        today_cnt = self._today_created_for_channel(cid)
        processed = 0
        total_created = 0
        total_reinforced = 0
        skipped_dup = 0
        skipped_market = 0
        errors: list[str] = []
        studied_titles: list[str] = []

        for cand in ranked:
            if processed >= limit:
                break
            if today_cnt + total_created >= daily_cap:
                break
            vid_url = _canonicalize_url(str(cand.get("url") or ""))
            if not vid_url:
                continue
            if self._is_already_harvested(cid, vid_url):
                skipped_dup += 1
                continue
            try:
                out = self.harvest_single_url(
                    channel_id=cid,
                    url=vid_url,
                    source_label=source_label or f"TikTok Đối Thủ @{handle}",
                    source_id=source_id,
                    source_meta=source_meta,
                    force=False,
                    check_topic=True,
                    check_market_fit=check_market_fit,
                    candidate_meta=cand,
                )
                if out.get("status") in {"skipped_market_filter", "skipped_off_topic"}:
                    skipped_market += 1
                    continue
                if out.get("status") == "ok":
                    processed += 1
                    total_created += int(out.get("created") or 0)
                    total_reinforced += int(out.get("reinforced") or 0)
                    studied_titles.append(str(out.get("title") or vid_url))
            except Exception as item_err:
                errors.append(f"{vid_url}: {item_err}")

        return {
            "status": "ok" if (processed > 0 or not errors) else "error",
            "source_kind": "tiktok_channel",
            "channel_id": cid,
            "url": clean_channel_url,
            "title": f"Kênh TikTok @{handle} ({processed} video viral)",
            "processed_items": processed,
            "created": total_created,
            "reinforced": total_reinforced,
            "skipped_duplicate": skipped_dup,
            "skipped_market_filter": skipped_market,
            "studied_titles": studied_titles,
            "errors": errors,
        }

    def harvest_single_url(
        self,
        *,
        channel_id: str,
        url: str,
        source_label: str = "",
        source_id: int | None = None,
        source_meta: Mapping[str, Any] | None = None,
        force: bool = False,
        check_topic: bool = False,
        check_market_fit: bool = True,
        candidate_meta: Mapping[str, Any] | None = None,
        published_at: str = "",
        publisher_name: str = "",
    ) -> dict[str, Any]:
        """Fetch a webpage, YouTube video, TikTok video, or TikTok competitor channel and distill patterns into KnowledgeVault."""
        cid = _clean_channel_id(channel_id)
        clean_url = _canonicalize_url(url)
        if not clean_url or not clean_url.startswith(("http://", "https://")):
            raise ValueError("URL không hợp lệ (cần bắt đầu bằng http://, https:// hoặc @username TikTok).")

        # Nếu dán thẳng link kênh TikTok (@theanh28, @beatvn) -> tự quét top video đột biến tương đối của kênh đó!
        if is_tiktok_channel_url(clean_url):
            return self.harvest_tiktok_channel(
                channel_id=cid,
                channel_url=clean_url,
                max_items=2,
                source_label=source_label,
                source_id=source_id,
                source_meta=source_meta,
                check_market_fit=check_market_fit,
            )

        if not force and self._is_already_harvested(cid, clean_url):
            return {
                "status": "skipped_duplicate",
                "channel_id": cid,
                "url": clean_url,
                "created": 0,
                "reinforced": 0,
                "entries": [],
            }

        is_tk_video = is_tiktok_video_url(clean_url)
        is_yt = is_youtube_url(clean_url)
        if is_tk_video:
            extracted = self._tiktok_extract_fn(clean_url, candidate_meta)
            kind_hint = "competitor_video"
            source_kind = "tiktok_video"
            prefix = "TikTok"
            ev_key = f"video:{clean_url}"
        elif is_yt:
            extracted = self._youtube_extract_fn(clean_url)
            kind_hint = "competitor_video"
            source_kind = "youtube"
            prefix = "YouTube"
            ev_key = f"video:{clean_url}"
        else:
            raw_html = self._fetch_fn(clean_url)
            extracted = extract_article_text_from_html(raw_html, url=clean_url)
            kind_hint = "publisher_article"
            source_kind = "url"
            prefix = "URL"
            ev_key = f"article:{clean_url}"

        title = str(extracted.get("title") or "").strip()
        text = str(extracted.get("text") or "").strip()
        if len(text) < 60:
            raise ValueError(f"Không trích xuất đủ nội dung sạch từ {clean_url} (quá ngắn hoặc bị chặn).")

        # P3 #16: Market (VN), language (vi), allowlist/blocklist & industry filter —
        # foreign or off-industry content NEVER automatically enters the Knowledge Vault!
        if check_market_fit:
            merged_cand: dict[str, Any] = dict(candidate_meta) if isinstance(candidate_meta, Mapping) else {}
            if extracted.get("username") and not merged_cand.get("username"):
                merged_cand["username"] = extracted["username"]
            if extracted.get("region") and not merged_cand.get("region"):
                merged_cand["region"] = extracted["region"]
            if extracted.get("country") and not merged_cand.get("country"):
                merged_cand["country"] = extracted["country"]
            if extracted.get("language") and not merged_cand.get("language"):
                merged_cand["language"] = extracted["language"]
            fit = evaluate_competitor_market_fit(
                channel_id=cid,
                url=clean_url,
                title=title,
                text=text,
                source_meta=source_meta,
                candidate_meta=merged_cand,
                check_topic=bool(check_topic or kind_hint == "competitor_video"),
            )
            if not fit["passed"]:
                self._record_harvested(
                    channel_id=cid,
                    url=clean_url,
                    title=f"[Lọc P3: {fit['reason']}] {title}"[:220],
                    entries_created=0,
                    source_id=source_id,
                )
                return {
                    "status": "skipped_market_filter" if fit["reason"] != "off_topic_industry" else "skipped_off_topic",
                    "filter_reason": fit["reason"],
                    "filter_detail": fit["detail"],
                    "detected_country": fit["detected_country"],
                    "detected_language": fit["detected_language"],
                    "channel_id": cid,
                    "url": clean_url,
                    "title": title,
                    "created": 0,
                    "reinforced": 0,
                    "entries": [],
                }
        elif check_topic and not _is_on_topic_for_channel(cid, title, text[:700]):
            self._record_harvested(
                channel_id=cid,
                url=clean_url,
                title=f"[Lệch chủ đề] {title}",
                entries_created=0,
                source_id=source_id,
            )
            return {
                "status": "skipped_off_topic",
                "channel_id": cid,
                "url": clean_url,
                "title": title,
                "created": 0,
                "reinforced": 0,
                "entries": [],
            }

        label = source_label or title or urllib.parse.urlsplit(clean_url).netloc
        host = urllib.parse.urlsplit(clean_url).netloc.lower().removeprefix("www.")
        resolved_publisher = str(publisher_name or "").strip()
        if not resolved_publisher:
            if is_tk_video:
                uname = str(extracted.get("username") or _extract_tiktok_handle(clean_url) or "").strip()
                resolved_publisher = f"TikTok @{uname}" if uname else "TikTok"
            elif is_yt:
                resolved_publisher = str(extracted.get("uploader") or "YouTube").strip()
            else:
                resolved_publisher = host or label
        resolved_pub_at = str(published_at or extracted.get("published_at") or "").strip() or _utc_now()
        related_vids = [clean_url] if (is_tk_video or is_yt) else []

        # P3 #17: NEVER store raw long competitor transcript or full caption in evidence_excerpt!
        if kind_hint == "competitor_video":
            v_views = int(extracted.get("views") or (candidate_meta or {}).get("view_count") or 0)
            v_score = (candidate_meta or {}).get("viral_score")
            score_note = f", viral_score={float(v_score):.2f}" if v_score is not None else ""
            excerpt = (
                f"Quan sát pattern cấu trúc từ {resolved_publisher} "
                f"({v_views:,} views{score_note}) — chỉ trích xuất pattern kỹ thuật, không lưu lời thoại gốc."
            )
        else:
            excerpt = re.sub(r"\s+", " ", text).strip()[:320]

        distilled = self.vault.distill_raw_knowledge(
            channel_id=cid,
            raw_text=text,
            source_type=kind_hint,
            source_label=f"{prefix}: {label}",
            evidence_key=ev_key,
            source_url=clean_url,
            publisher_name=resolved_publisher,
            published_at=resolved_pub_at,
            evidence_excerpt=excerpt,
            related_videos=related_vids,
            verification_method="unverified_observation",
            gemini_fn=self._gemini_fn,
            allow_heuristic_fallback=False,
        )
        self._record_harvested(
            channel_id=cid,
            url=clean_url,
            title=title or label,
            entries_created=int(distilled.get("created") or 0),
            source_id=source_id,
        )
        return {
            "status": "ok",
            "source_kind": source_kind,
            "title": title,
            "url": clean_url,
            "word_count": int(extracted.get("word_count") or 0),
            "viral_score": (candidate_meta or {}).get("viral_score"),
            "viral_metrics": (candidate_meta or {}).get("viral_metrics"),
            **distilled,
        }

    def harvest_source(
        self,
        source_id: int,
        *,
        max_items: int | None = None,
        daily_cap: int = DEFAULT_MAX_DAILY_ENTRIES_PER_CHANNEL,
    ) -> dict[str, Any]:
        """Run harvesting for 1 registered source (RSS / Google Trends / URL / YouTube)."""
        with _HARVEST_LOCK, self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM knowledge_sources WHERE id = ?", (int(source_id),)
            ).fetchone()
        if row is None:
            raise ValueError(f"Không tìm thấy nguồn học #{source_id}.")

        src = self._row_to_source(row)
        cid = src["channel_id"]
        stype = src["source_type"]
        limit = max(1, int(max_items or src["max_items_per_run"] or 2))

        # P3 #16: Enforce competitor/market policy at source level before harvesting
        src_fit = evaluate_competitor_market_fit(
            channel_id=cid,
            url=src["url"],
            source_meta=src,
            check_topic=True,
        )
        if not src_fit["passed"]:
            with _HARVEST_LOCK, self._connect() as conn:
                conn.execute(
                    "UPDATE knowledge_sources SET last_harvested_at = ?, last_status = ?, last_error = ? WHERE id = ?",
                    (_utc_now(), "skipped_market_filter", src_fit["detail"][:260], int(src["id"])),
                )
            return {
                "source_id": src["id"],
                "channel_id": cid,
                "label": src["label"],
                "source_type": stype,
                "status": "skipped_market_filter",
                "filter_reason": src_fit["reason"],
                "filter_detail": src_fit["detail"],
                "processed_items": 0,
                "created": 0,
                "reinforced": 0,
                "skipped_duplicate": 0,
                "skipped_off_topic": 1 if src_fit["reason"] == "off_topic_industry" else 0,
                "skipped_market_filter": 1,
                "errors": [],
            }

        today_cnt = self._today_created_for_channel(cid)
        if today_cnt >= daily_cap:
            return {
                "source_id": src["id"],
                "channel_id": cid,
                "label": src["label"],
                "source_type": stype,
                "status": "skipped_daily_cap",
                "processed_items": 0,
                "created": 0,
                "reinforced": 0,
                "skipped_duplicate": 0,
                "skipped_off_topic": 0,
                "daily_cap": daily_cap,
                "errors": [],
            }

        total_created = 0
        total_reinforced = 0
        processed = 0
        skipped_dup = 0
        skipped_off_topic = 0
        skipped_market_filter = 0
        errors: list[str] = []

        try:
            if stype in {"url", "youtube", "tiktok_video"}:
                out = self.harvest_single_url(
                    channel_id=cid,
                    url=src["url"],
                    source_label=src["label"],
                    source_id=src["id"],
                    source_meta=src,
                    force=False,
                    check_topic=True,
                    check_market_fit=True,
                )
                total_created += int(out.get("created") or 0)
                total_reinforced += int(out.get("reinforced") or 0)
                processed = 1 if out.get("status") == "ok" else 0
                if out.get("status") == "skipped_duplicate":
                    skipped_dup += 1
                elif out.get("status") in {"skipped_market_filter", "skipped_off_topic"}:
                    skipped_market_filter += 1

            elif stype == "tiktok_channel":
                out = self.harvest_tiktok_channel(
                    channel_id=cid,
                    channel_url=src["url"],
                    max_items=limit,
                    source_label=src["label"],
                    source_id=src["id"],
                    source_meta=src,
                    daily_cap=daily_cap,
                    check_market_fit=True,
                )
                processed = int(out.get("processed_items") or 0)
                total_created += int(out.get("created") or 0)
                total_reinforced += int(out.get("reinforced") or 0)
                skipped_dup += int(out.get("skipped_duplicate") or 0)
                skipped_market_filter += int(out.get("skipped_market_filter") or 0)
                errors.extend(out.get("errors") or [])

            elif stype == "google_trends":
                xml_text = self._fetch_fn(src["url"])
                trends = parse_rss_feed(xml_text, is_google_trends=True)[:10]
                if not trends:
                    raise ValueError("Google Trends RSS không trả về xu hướng nào.")
                today_key = datetime.now(timezone.utc).strftime("%Y-%m-%d")
                sep = "&" if "?" in src["url"] else "?"
                pseudo_url = f"{src['url']}{sep}_harvest_day={today_key}"
                if self._is_already_harvested(cid, pseudo_url):
                    skipped_dup = 1
                else:
                    from shared.core.editorial.domestic_scope import evaluate_domestic_life_scope

                    filtered_trends = [
                        tr
                        for tr in trends
                        if evaluate_domestic_life_scope(
                            title=str(tr.get("title") or ""),
                            description=str(tr.get("summary") or ""),
                            stage="hermes_learning",
                        ).decision
                        == "ALLOW"
                    ]
                    if not filtered_trends:
                        skipped_market_filter += len(trends)
                    else:
                        lines = [f"Tổng hợp Google Trends Việt Nam (đời sống trong nước) ngày {today_key}:"]
                        for idx, tr in enumerate(filtered_trends, 1):
                            traffic_str = f" ({tr['traffic']})" if tr.get("traffic") else ""
                            news_str = f" — {tr['summary']}" if tr.get("summary") else ""
                            lines.append(f"{idx}. {tr['title']}{traffic_str}{news_str}")
                        briefing = "\n".join(lines)
                        distilled = self.vault.distill_raw_knowledge(
                            channel_id=cid,
                            raw_text=briefing,
                            source_type="trend_signal",
                            source_label=f"Google Trends VN ({today_key})",
                            evidence_key=f"trend:{pseudo_url}",
                            source_url=src["url"],
                            publisher_name="Google Trends VN",
                            published_at=_utc_now(),
                            evidence_excerpt=re.sub(r"\s+", " ", briefing).strip()[:320],
                            verification_method="unverified_observation",
                            gemini_fn=self._gemini_fn,
                            allow_heuristic_fallback=False,
                        )
                        total_created += int(distilled.get("created") or 0)
                        total_reinforced += int(distilled.get("reinforced") or 0)
                    processed = 1
                    self._record_harvested(
                        channel_id=cid,
                        url=pseudo_url,
                        title=f"Google Trends VN {today_key} ({len(trends)} chủ đề nóng)",
                        entries_created=total_created,
                        source_id=src["id"],
                    )

            else:  # rss
                xml_text = self._fetch_fn(src["url"])
                feed_items = parse_rss_feed(xml_text, is_google_trends=False)
                for item in feed_items:
                    if processed >= limit:
                        break
                    if today_cnt + total_created >= daily_cap:
                        break
                    item_url = str(item.get("url") or "").strip()
                    if not item_url:
                        continue
                    if self._is_already_harvested(cid, item_url):
                        skipped_dup += 1
                        continue
                    try:
                        out = self.harvest_single_url(
                            channel_id=cid,
                            url=item_url,
                            source_label=f"{src['label']} — {item.get('title', '')}",
                            source_id=src["id"],
                            source_meta=src,
                            force=False,
                            check_topic=True,
                            check_market_fit=True,
                            published_at=str(item.get("pub_date") or ""),
                            publisher_name=str(src["label"] or ""),
                        )
                        if out.get("status") == "skipped_off_topic":
                            skipped_off_topic += 1
                            continue
                        if out.get("status") == "skipped_market_filter":
                            skipped_market_filter += 1
                            continue
                        if out.get("status") == "ok":
                            processed += 1
                            total_created += int(out.get("created") or 0)
                            total_reinforced += int(out.get("reinforced") or 0)
                    except Exception as item_err:
                        errors.append(f"{item_url}: {item_err}")

            status_str = "ok" if not errors else ("partial" if processed > 0 else "error")
            last_err = "; ".join(errors[:2])[:260]
        except Exception as exc:
            status_str = "error"
            last_err = str(exc)[:260]
            errors.append(last_err)

        with _HARVEST_LOCK, self._connect() as conn:
            conn.execute(
                """
                UPDATE knowledge_sources
                SET last_harvested_at = ?, last_status = ?, last_error = ?,
                    total_entries_created = total_entries_created + ?
                WHERE id = ?
                """,
                (_utc_now(), status_str, last_err, int(total_created), int(src["id"])),
            )

        return {
            "source_id": src["id"],
            "channel_id": cid,
            "label": src["label"],
            "source_type": stype,
            "status": status_str,
            "processed_items": processed,
            "created": total_created,
            "reinforced": total_reinforced,
            "skipped_duplicate": skipped_dup,
            "skipped_off_topic": skipped_off_topic,
            "skipped_market_filter": skipped_market_filter,
            "errors": errors,
        }

    def harvest_channel(
        self,
        channel_id: str | None = None,
        *,
        daily_cap: int = DEFAULT_MAX_DAILY_ENTRIES_PER_CHANNEL,
    ) -> dict[str, Any]:
        """Run all enabled sources for one channel (or all channels when channel_id is omitted)."""
        self.ensure_default_sources()
        sources = self.list_sources(channel_id=channel_id, include_global=bool(channel_id))
        enabled_sources = [s for s in sources if s["enabled"]]

        results: list[dict[str, Any]] = []
        total_created = 0
        total_reinforced = 0
        for src in enabled_sources:
            res = self.harvest_source(src["id"], daily_cap=daily_cap)
            results.append(res)
            total_created += int(res.get("created") or 0)
            total_reinforced += int(res.get("reinforced") or 0)

        return {
            "ran_at": _utc_now(),
            "channel_id": _clean_channel_id(channel_id) if channel_id else "ALL",
            "sources_ran": len(results),
            "created": total_created,
            "reinforced": total_reinforced,
            "results": results,
        }
