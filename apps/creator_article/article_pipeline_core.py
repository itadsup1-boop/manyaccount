#!/usr/bin/env python3
"""Article Creator pipeline entrypoint & thin stage orchestrator.

Stage implementations live in ``apps/creator_article/pipeline/``:
- ``config.py``: env, Supabase client, tracing, production job snapshot, cleanup
- ``processed_store.py``: processed URL locking + Supabase/local fallback store
- ``crawl_stage.py``: category discovery, SourceRanker, article crawl & Story Dedup
- ``script_stage.py``: AI analysis, single repair, Content/Evidence/Visual/Editorial gates
- ``render_stage.py``: locked-script production pipeline + legacy slideshow fallback & VideoQA
- ``publish_stage.py``: Drive upload, Google Sheet persistence, Story Dedup & Production Ledger
"""

from __future__ import annotations

import os
import sys
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

_PROJECT_ROOT = Path(__file__).resolve().parents[2]
if str(_PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(_PROJECT_ROOT))
_CURRENT_DIR = Path(__file__).resolve().parent
if str(_CURRENT_DIR) not in sys.path:
    sys.path.insert(0, str(_CURRENT_DIR))

from article_crawler import ArticleCrawler  # noqa: E402
from category_crawler import CategoryCrawler  # noqa: E402
from image_searcher import ImageSearcher  # noqa: E402
from shared.core.pipeline_state import PipelineLifecycle  # noqa: E402

from apps.creator_article.pipeline.config import (  # noqa: E402
    ARTICLE_DELAY_SECONDS,
    ARTICLE_SUCCESS_BATCH_SIZE,
    ENV,
    ENV_FILE,
    PROJECT_ROOT,
    QUALITY_LOG_PATH,
    SUPABASE_KEY,
    SUPABASE_URL,
    VOICE_PROFILE_ID,
    append_article_quality_log as _append_quality_log,
    cleanup_job,
    cleanup_old_jobs,
    load_env,
    save_production_job_snapshot as _save_production_job_snapshot,
    supabase_client,
    trace_pipeline_step,
)
from apps.creator_article.pipeline.crawl_stage import (  # noqa: E402
    crawl_and_dedup_article,
    select_category_candidates,
)
from apps.creator_article.pipeline.processed_store import (  # noqa: E402
    ARTICLE_LINK_LOCK,
    ARTICLE_LINKS_IN_PROGRESS,
    ARTICLE_PROCESSED_LINKS_CONFIG_KEY,
    ARTICLE_PROCESSED_LINKS_FALLBACK_PATH,
    ARTICLE_PROCESSED_STORE_LOCK,
    is_article_processed,
    is_link_in_local_processed as _is_link_in_local_processed,
    load_db_processed_links as _load_db_processed_links,
    load_local_processed_links as _load_local_processed_links,
    mark_article_processed,
    mark_link_db_processed as _mark_link_db_processed,
    mark_link_local_processed as _mark_link_local_processed,
    normalize_article_url as _normalize_article_url,
    release_article_link as _release_article_link,
    reserve_article_link as _reserve_article_link,
    save_db_processed_links as _save_db_processed_links,
)
from apps.creator_article.pipeline.publish_stage import (  # noqa: E402
    upload_and_publish_article,
)
from apps.creator_article.pipeline.render_stage import (  # noqa: E402
    render_legacy_slideshow_video,
    render_production_job_video,
)
from apps.creator_article.pipeline.script_stage import (  # noqa: E402
    generate_and_validate_article_script,
)


def _trace_pipeline_step(channel_id, article_url, stage, event, **kwargs):
    return trace_pipeline_step(
        channel_id,
        article_url,
        stage,
        event,
        normalize_url_fn=_normalize_article_url,
        **kwargs,
    )


class ArticlePipelineCore:
    def __init__(self):
        self.cat_crawler = CategoryCrawler()
        self.art_crawler = ArticleCrawler()
        self.img_searcher = ImageSearcher()
        self.temp_dir = os.path.join(PROJECT_ROOT, "temp")
        os.makedirs(self.temp_dir, exist_ok=True)

    def _is_article_processed(self, url):
        return is_article_processed(url)

    def _mark_article_processed(self, url):
        return mark_article_processed(url)

    def process_channel_independently(
        self,
        id_tiktok,
        channel_sources,
        success_limit=ARTICLE_SUCCESS_BATCH_SIZE,
    ):
        """Chạy một profile đến khi đủ số video thành công rồi nhường kênh."""
        completed_count = 0
        print(
            f"\n[KÊNH {id_tiktok}] 🟢 Mở lượt xử lý với "
            f"{len(channel_sources)} danh mục báo; mục tiêu {success_limit} video thành công."
        )

        for source in channel_sources:
            if completed_count >= success_limit:
                break
            sid = source["id"]
            category_url = source["category_url"]

            batch_urls, handled_urls, links_to_process = select_category_candidates(
                self.cat_crawler,
                id_tiktok=id_tiktok,
                source=source,
                is_processed_fn=self._is_article_processed,
                mark_processed_fn=self._mark_article_processed,
            )
            if not batch_urls and not links_to_process:
                continue

            for article_index, candidate in enumerate(links_to_process):
                if completed_count >= success_limit:
                    print(
                        f"[KÊNH {id_tiktok}] 🔄 Đã hoàn thành đủ "
                        f"{success_limit} video; chuyển sang profile kế tiếp."
                    )
                    break
                if article_index > 0 and ARTICLE_DELAY_SECONDS > 0:
                    print(
                        f"[KÊNH {id_tiktok}] ⏸️ Nghỉ {ARTICLE_DELAY_SECONDS}s "
                        "trước bài kế tiếp để tránh quá tải ChatGPT..."
                    )
                    time.sleep(ARTICLE_DELAY_SECONDS)

                article_url = candidate["url"]
                source_rank = candidate.get("source_rank", {})
                processed_url = _reserve_article_link(article_url)
                if not processed_url:
                    print(
                        f"[KÊNH {id_tiktok}] ⏭️ Bỏ qua link đang được "
                        f"luồng khác xử lý: {_normalize_article_url(article_url)}"
                    )
                    continue
                print(f"\n[KÊNH {id_tiktok}] 🕷️ Đang xử lý: {article_url}")
                print(
                    f"[KÊNH {id_tiktok}] 🧭 SourceRanker: "
                    f"{source_rank.get('total_score', 0)}/100 ({source_rank.get('status', 'unscored')})"
                )
                try:
                    if self._is_article_processed(processed_url):
                        print(
                            f"[KÊNH {id_tiktok}] ⏭️ Link vừa được lưu bởi tiến trình khác, bỏ qua: {processed_url}"
                        )
                        continue

                    result = self.process_single_article(
                        id_tiktok,
                        sid,
                        article_url,
                        hide_chrome=bool(source.get("hide_chrome", False)),
                    )
                    if not result:
                        print(
                            f"[KÊNH {id_tiktok}] ❌ Xử lý thất bại bài {article_url}. "
                            "Giữ lại để thử ở vòng sau và tiếp tục tìm bài khác cho đủ sản lượng."
                        )
                        continue

                    try:
                        self._mark_article_processed(processed_url)
                        handled_urls.add(processed_url)
                        print(f"[KÊNH {id_tiktok}] ✅ Đã lưu link đã xử lý: {processed_url}")
                    except Exception as exc:
                        print(f"[KÊNH {id_tiktok}] ⚠️ Lỗi cập nhật DB: {exc}")
                    if result is True:
                        completed_count += 1
                        print(
                            f"[KÊNH {id_tiktok}] 🎬 Sản lượng lượt này: {completed_count}/{success_limit} video."
                        )
                finally:
                    _release_article_link(processed_url)

            batch_fully_handled = batch_urls and all(url in handled_urls for url in batch_urls)
            if batch_fully_handled:
                safe_checkpoint = batch_urls[0]
                try:
                    supabase_client.table("article_sources").update(
                        {"last_article_url": safe_checkpoint}
                    ).eq("id", sid).execute()
                    print(
                        f"[KÊNH {id_tiktok}] ☁️ Batch hoàn tất, cập nhật "
                        f"last_article_url an toàn: {safe_checkpoint}"
                    )
                except Exception as exc:
                    print(f"[KÊNH {id_tiktok}] ⚠️ Lỗi cập nhật checkpoint: {exc}")
            elif batch_urls:
                print(
                    f"[KÊNH {id_tiktok}] 📥 Giữ nguyên last_article_url vì batch còn bài chưa xử lý."
                )

            print(
                f"[KÊNH {id_tiktok}] 🏁 Hoàn thành danh mục: {category_url}. Chuyển sang danh mục tiếp theo..."
            )

        print(
            f"\n[KÊNH {id_tiktok}] 🛑 Kết thúc lượt: {completed_count}/{success_limit} video thành công."
        )
        return completed_count

    def process_single_article(
        self,
        id_tiktok,
        sid,
        article_url,
        *,
        operator_instruction="",
        manual_approval=False,
        on_success=None,
        on_error=None,
        hide_chrome=False,
    ):
        """Xử lý 1 bài báo từ A-Z. Trả về True nếu upload thành công, 'skipped' nếu bỏ qua, False nếu lỗi."""
        if self._is_article_processed(article_url):
            print(
                f"   [KÊNH {id_tiktok}] ⏭️ Link đã tồn tại trong kho chống trùng, "
                f"không xử lý lại: {_normalize_article_url(article_url)}"
            )
            return True

        job_dir = os.path.join(self.temp_dir, f"article_{int(time.time())}_{id_tiktok}")
        lifecycle = PipelineLifecycle("article", article_url)
        _trace_pipeline_step(id_tiktok, article_url, "selected", "start")
        quality_score = 0
        qa_result = None
        source_metadata = {"source_url": article_url, "content_hash": ""}

        try:
            crawl_out = crawl_and_dedup_article(
                self.art_crawler,
                id_tiktok=id_tiktok,
                article_url=article_url,
                job_dir=job_dir,
                manual_approval=manual_approval,
            )
            source_metadata = crawl_out["source_metadata"]
            if crawl_out["status"] == "skipped":
                return "skipped"

            script_out = generate_and_validate_article_script(
                lifecycle=lifecycle,
                id_tiktok=id_tiktok,
                article_url=article_url,
                article_data=crawl_out["article_data"],
                art_title=crawl_out["art_title"],
                art_content=crawl_out["art_content"],
                source_verification_text=crawl_out["source_verification_text"],
                source_metadata=source_metadata,
                operator_instruction=operator_instruction,
                manual_approval=manual_approval,
                hide_chrome=hide_chrome,
            )
            source_metadata = script_out["source_metadata"]
            if script_out["status"] == "skipped":
                return "skipped"
            if script_out["status"] != "ok":
                return False

            ai_result = script_out["ai_result"]
            quality_score = script_out["quality_score"]
            prod_job_id = script_out["prod_job_id"]
            prod_report = script_out["prod_report"]
            decision_id = str(script_out.get("decision_id") or "")

            use_production_pipeline = bool(
                prod_job_id
                and isinstance(ai_result.get("beats"), list)
                and len(ai_result.get("beats") or []) > 0
                and (prod_report is None or prod_report.passed)
            )
            if use_production_pipeline:
                render_out = render_production_job_video(
                    lifecycle=lifecycle,
                    id_tiktok=id_tiktok,
                    article_url=article_url,
                    job_dir=job_dir,
                    prod_job_id=prod_job_id,
                    quality_score=quality_score,
                    source_metadata=source_metadata,
                    decision_id=decision_id,
                    article_data=crawl_out["article_data"],
                )
            else:
                render_out = render_legacy_slideshow_video(
                    self.img_searcher,
                    lifecycle=lifecycle,
                    id_tiktok=id_tiktok,
                    article_url=article_url,
                    article_data=crawl_out["article_data"],
                    ai_result=ai_result,
                    job_dir=job_dir,
                    quality_score=quality_score,
                    source_metadata=source_metadata,
                )
                if render_out["status"] == "skipped":
                    return "skipped"

            qa_result = render_out["qa_result"]
            return upload_and_publish_article(
                lifecycle=lifecycle,
                id_tiktok=id_tiktok,
                article_url=article_url,
                article_data=crawl_out["article_data"],
                art_title=crawl_out["art_title"],
                art_content=crawl_out["art_content"],
                ai_result=ai_result,
                output_video_path=render_out["output_video_path"],
                qa_result=qa_result,
                quality_score=quality_score,
                source_metadata=source_metadata,
                mark_processed_fn=self._mark_article_processed,
                on_success=on_success,
                decision_id=decision_id,
                prod_job_id=str(prod_job_id or ""),
            )
        except Exception as error:
            failure = lifecycle.fail_from_exception(error)
            _trace_pipeline_step(
                id_tiktok,
                article_url,
                failure.stage,
                "failed",
                message=failure.message,
                error_code=failure.error_code,
                retryable=failure.retryable,
            )
            _append_quality_log(
                "article",
                id_tiktok,
                quality_score,
                "failed",
                stage=failure.stage,
                item_id=article_url,
                error_code=failure.error_code,
                retryable=failure.retryable,
                message=failure.message,
                qa=qa_result.to_dict() if qa_result else None,
                **source_metadata,
            )
            print(f"   [KÊNH {id_tiktok}] ❌ {failure.error_code} ({failure.stage}): {failure.message}")
            if on_error:
                try:
                    on_error(f"{failure.error_code}: {failure.message}")
                except Exception as callback_error:
                    print(f"   [KÊNH {id_tiktok}] ⚠️ Gửi thông báo lỗi thất bại: {callback_error}")
            return False
        finally:
            self._cleanup_job(job_dir)

    def run_once(self):
        print("\n" + "=" * 50)
        print("🚀 KHỞI ĐỘNG CỖ MÁY BÁO MẠNG -> VIDEO (CHẠY SONG SONG THEO KÊNH)")
        print("=" * 50)

        try:
            res = supabase_client.table("article_sources").select("*").eq("is_active", True).execute()
            sources = res.data or []
        except Exception as exc:
            print(f"❌ Lỗi lấy nguồn Database: {exc}")
            return

        if not sources:
            print("📭 Không có nguồn báo nào đang bật.")
            return

        channels_arg = None
        if "--channels" in sys.argv:
            idx = sys.argv.index("--channels")
            channels_arg = {
                c.strip().lstrip("@").lower()
                for c in sys.argv[idx + 1].split(",")
                if c.strip()
            }

        channels_map: dict[str, list[dict]] = {}
        ordered_sources = sorted(
            sources,
            key=lambda item: (
                str(item.get("created_at") or ""),
                str(item.get("id_tiktok") or ""),
                str(item.get("id") or ""),
            ),
        )
        for source in ordered_sources:
            tid = source["id_tiktok"]
            if channels_arg is not None and str(tid or "").strip().lstrip("@").lower() not in channels_arg:
                continue
            channels_map.setdefault(tid, []).append(source)

        print(f"🌐 Tìm thấy {len(channels_map)} Kênh Tiktok cần chạy.")

        try:
            configured_workers = int(ENV.get("ARTICLE_MAX_CHANNEL_WORKERS", "3"))
        except (TypeError, ValueError):
            configured_workers = 3
        max_workers = max(1, min(len(channels_map), configured_workers if configured_workers > 0 else 3))
        print(
            f"⚙️ Chạy song song {max_workers}/{len(channels_map)} kênh "
            f"(mỗi kênh 1 tác vụ, tối đa {configured_workers} tác vụ cùng lúc); "
            f"mỗi kênh tối đa {ARTICLE_SUCCESS_BATCH_SIZE} video thành công."
        )

        def run_channel(channel_item):
            id_tiktok, channel_sources = channel_item
            print(f"\n🔁 Khởi động worker độc lập cho kênh: {id_tiktok}")
            worker = ArticlePipelineCore()
            return id_tiktok, worker.process_channel_independently(
                id_tiktok,
                channel_sources,
                success_limit=ARTICLE_SUCCESS_BATCH_SIZE,
            )

        with ThreadPoolExecutor(
            max_workers=max_workers,
            thread_name_prefix="article-channel",
        ) as executor:
            futures = [executor.submit(run_channel, channel_item) for channel_item in channels_map.items()]
            for future in as_completed(futures):
                try:
                    channel_id, completed_count = future.result()
                    print(
                        f"\n✅ Worker kênh {channel_id} kết thúc: "
                        f"{completed_count}/{ARTICLE_SUCCESS_BATCH_SIZE} video thành công."
                    )
                except Exception as exc:
                    print(f"\n❌ Worker Article lỗi nhưng các kênh khác vẫn tiếp tục: {exc}")

        print("\n✅ TẤT CẢ CÁC KÊNH ĐÃ HOÀN THÀNH CHU TRÌNH.")

    def _cleanup_job(self, job_dir):
        cleanup_job(job_dir)

    def _cleanup_old_jobs(self):
        cleanup_old_jobs(self.temp_dir)

    def run_loop(self):
        self._cleanup_old_jobs()
        while True:
            self.run_once()
            print("\n⏳ Chờ 30 phút để quét lại...")
            time.sleep(30 * 60)


if __name__ == "__main__":
    mode = sys.argv[1] if len(sys.argv) > 1 else "run-once"
    core = ArticlePipelineCore()
    if mode == "start":
        core.run_loop()
    else:
        core.run_once()
