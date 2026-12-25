"""Stage 1 (Crawl): Category candidate selection, ranking, article crawling & Story Dedup."""

from __future__ import annotations

from typing import Any

from apps.creator_article.pipeline.config import trace_pipeline_step
from apps.creator_article.pipeline.processed_store import normalize_article_url
from shared.core.pipeline_state import PipelineStageError
from shared.core.prompt_builder import get_content_profile
from shared.core.rights_guard import guard_source_rights
from shared.core.source_ranker import rank_candidates, should_process_candidate
from shared.core.story_dedup import build_story_fingerprint, check_duplicate_story


def select_category_candidates(
    cat_crawler,
    *,
    id_tiktok: str,
    source: dict,
    is_processed_fn,
    mark_processed_fn,
) -> tuple[list[str], set[str], list[dict]]:
    """Scan a news category and return ``(batch_urls, handled_urls, links_to_process)``."""
    category_url = source["category_url"]
    last_article_url = source.get("last_article_url")
    print(f"\n[KÊNH {id_tiktok}] 📡 Quét danh mục: {category_url}")

    # P0 Bullet 1: Reject political / legal / policy / state / international / homepage feeds from auto-scan
    from shared.core.editorial.domestic_scope import (
        evaluate_domestic_life_scope,
        evaluate_source_category_scope,
    )

    cat_scope = evaluate_source_category_scope(
        url=category_url,
        category=str(source.get("category") or ""),
        label=str(source.get("source_name") or ""),
        source_type="article",
    )
    if not cat_scope.passed:
        print(f"[KÊNH {id_tiktok}] ⛔ [P0 Chuyên mục tự động] {cat_scope.reason}")
        return [], set(), []

    candidates = cat_crawler.get_latest_article_candidates(category_url, max_links=20)
    if not candidates:
        print(f"[KÊNH {id_tiktok}] ⚠️ Không tìm thấy bài báo nào trong danh mục.")
        return [], set(), []

    batch_urls: list[str] = []
    handled_urls: set[str] = set()
    eligible_candidates: list[dict] = []
    normalized_last_article_url = normalize_article_url(last_article_url)

    for candidate in candidates:
        link = candidate.get("url", "")
        normalized_link = normalize_article_url(link)
        if normalized_link and normalized_link == normalized_last_article_url:
            break
        if not normalized_link:
            continue
        batch_urls.append(normalized_link)
        if is_processed_fn(normalized_link):
            print(f"[KÊNH {id_tiktok}] ⏭️ Bỏ qua link đã tồn tại: {normalized_link}")
            handled_urls.add(normalized_link)
            continue
        eligible_candidates.append(candidate)

    editorial_profile = get_content_profile(id_tiktok)
    ranked_candidates = rank_candidates(
        eligible_candidates,
        editorial_profile,
        source_type="article",
    )

    links_to_process: list[dict] = []
    batch_fingerprints = []
    for candidate in ranked_candidates:
        link = candidate.get("url", "")
        normalized_cand_url = normalize_article_url(link)
        source_rank = candidate.get("source_rank", {})
        if not should_process_candidate(candidate):
            print(
                f"[KÊNH {id_tiktok}] ⏭️ SourceRanker loại bài "
                f"{source_rank.get('total_score', 0)}/100: {link}"
            )
            handled_urls.add(normalized_cand_url)
            continue

        cand_title = str(candidate.get("title") or "").strip()
        cand_summary = str(candidate.get("summary") or candidate.get("description") or "").strip()

        # P0 Bullet 2: Filter title + description BEFORE crawling/downloading article media
        pre_scope = evaluate_domestic_life_scope(
            title=cand_title,
            description=cand_summary,
            url=normalized_cand_url,
            source_type="article",
            stage="pre_download",
        )
        if not pre_scope.passed:
            print(f"[KÊNH {id_tiktok}] ⛔ [P0 Phạm vi đời sống - Pre-Crawl] {pre_scope.decision}: {pre_scope.reason}")
            handled_urls.add(normalized_cand_url)
            continue
        if cand_title:
            dup_story = check_duplicate_story(
                title=cand_title,
                body=cand_summary,
                url=normalized_cand_url,
                channel_id=id_tiktok,
                extra_fingerprints=batch_fingerprints,
            )
            if dup_story.is_duplicate:
                dup_msg = (
                    f"Trùng sự kiện ({dup_story.reason}) với bài đã có: "
                    f"'{dup_story.matched_title[:65]}' ({dup_story.matched_url})"
                )
                trace_pipeline_step(
                    id_tiktok,
                    normalized_cand_url,
                    "story_dedup_pre",
                    "skipped",
                    normalize_url_fn=normalize_article_url,
                    message=dup_msg,
                )
                print(
                    f"[KÊNH {id_tiktok}] ⏭️ [Chống trùng sự kiện] Bỏ qua bài cùng vụ việc "
                    f"({dup_story.reason}) với bài đã có: '{dup_story.matched_title[:65]}' ({dup_story.matched_url})"
                )
                if dup_story.similarity >= 0.85:
                    try:
                        mark_processed_fn(normalized_cand_url)
                    except Exception:
                        pass
                handled_urls.add(normalized_cand_url)
                continue

        rights = guard_source_rights(candidate, source)
        if not rights.passed:
            print(f"[KÊNH {id_tiktok}] ⛔ RightsGuard chặn nguồn: {' '.join(rights.errors)}")
            handled_urls.add(normalized_cand_url)
            continue
        if rights.requires_review:
            print(f"[KÊNH {id_tiktok}] ⚠️ RightsGuard: {' '.join(rights.warnings)}")

        if cand_title:
            batch_fingerprints.append(
                build_story_fingerprint(
                    title=cand_title,
                    body=cand_summary,
                    url=normalized_cand_url,
                    channel_id=id_tiktok,
                )
            )
        links_to_process.append(candidate)

    if links_to_process:
        print(
            f"[KÊNH {id_tiktok}] 🔥 SourceRanker chọn "
            f"{len(links_to_process)} bài; xử lý điểm cao trước."
        )
    else:
        print(f"[KÊNH {id_tiktok}] ✅ Không còn bài cần sản xuất trong batch.")

    return batch_urls, handled_urls, links_to_process


def crawl_and_dedup_article(
    art_crawler,
    *,
    id_tiktok: str,
    article_url: str,
    job_dir: str,
    manual_approval: bool,
) -> dict[str, Any]:
    """Crawl one article, enforce minimum length, and run post-crawl Story Dedup."""
    trace_pipeline_step(
        id_tiktok, article_url, "crawl", "started", normalize_url_fn=normalize_article_url
    )
    article_data = art_crawler.crawl(article_url, job_dir)
    if not article_data:
        raise PipelineStageError(
            "selected", "ARTICLE_CRAWL_FAILED", "Không cào được nội dung bài báo."
        )

    source_content = str(
        article_data.get("clean_content") or article_data.get("content") or ""
    ).strip()
    source_verification_text = str(
        article_data.get("clean_content_full") or source_content
    ).strip()
    source_metadata = {
        "source_url": article_data.get("source_url") or article_url,
        "content_hash": article_data.get("content_hash") or "",
    }
    if len(source_content) < 200:
        raise PipelineStageError(
            "selected",
            "ARTICLE_CONTENT_TOO_THIN",
            "Nội dung sạch của bài báo quá ngắn để kiểm chứng và viết kịch bản.",
            retryable=False,
        )

    trace_pipeline_step(
        id_tiktok,
        article_url,
        "crawl",
        "completed",
        normalize_url_fn=normalize_article_url,
        metadata={
            "content_chars": len(source_content),
            "images": len(article_data.get("images") or []),
            "videos": len(article_data.get("videos") or []),
        },
    )

    art_title = str(article_data.get("title") or "")
    art_content = str(article_data.get("clean_content") or article_data.get("content") or "")

    # P0 Bullet 2: Re-check FULL crawled article text & section BEFORE AI scripting/rendering (even with manual_approval)
    from shared.core.editorial.domestic_scope import evaluate_domestic_life_scope

    full_scope = evaluate_domestic_life_scope(
        title=art_title,
        description=str(article_data.get("description") or ""),
        body=art_content,
        category=str(article_data.get("category") or ""),
        url=normalize_article_url(article_url),
        source_type="article",
        stage="pre_render",
    )
    if not full_scope.passed:
        trace_pipeline_step(
            id_tiktok,
            article_url,
            "domestic_scope",
            "skipped",
            normalize_url_fn=normalize_article_url,
            message=full_scope.reason,
            metadata={"scope_decision": full_scope.to_dict()},
        )
        print(f"   [KÊNH {id_tiktok}] ⛔ [P0 Phạm vi đời sống - Toàn văn] {full_scope.decision}: {full_scope.reason}")
        return {
            "status": "skipped",
            "source_metadata": {**source_metadata, "scope_decision": full_scope.to_dict()},
        }

    if not manual_approval:
        dup_story = check_duplicate_story(
            title=art_title,
            body=art_content,
            url=normalize_article_url(article_url),
            channel_id=id_tiktok,
        )
        if dup_story.is_duplicate:
            dup_msg = (
                f"Trùng sự kiện ({dup_story.reason}) với bài đã làm: "
                f"'{dup_story.matched_title[:70]}' ({dup_story.matched_url})"
            )
            trace_pipeline_step(
                id_tiktok,
                article_url,
                "story_dedup",
                "skipped",
                normalize_url_fn=normalize_article_url,
                message=dup_msg,
            )
            print(
                f"   [KÊNH {id_tiktok}] ⏭️ [Chống trùng sự kiện] {dup_msg} → Bỏ qua không làm lại!"
            )
            return {"status": "skipped", "source_metadata": source_metadata}

    return {
        "status": "ok",
        "article_data": article_data,
        "art_title": art_title,
        "art_content": art_content,
        "source_verification_text": source_verification_text,
        "source_metadata": source_metadata,
    }
