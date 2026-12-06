"""Auto-Knowledge Harvester facade composing cohesive submodules under ``harvester/``.

Decomposed from a 2,397-line monolith into:
- ``harvester/constants.py``    (default sources, market rules, regexes)
- ``harvester/scout.py``        (URL utils, P3 relative viral scoring, market-fit gate)
- ``harvester/extractors.py``   (TikTok, HTML, YouTube subtitle, RSS extractors)
- ``harvester/store_mixin.py``  (SQLite schema, source/history CRUD)
- ``harvester/runner_mixin.py`` (harvest orchestration for TikTok/URL/RSS/channel)

Preserves 100% of public and private symbols for backward compatibility.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from shared.core.learning import knowledge_vault as _kv
from shared.core.learning.harvester.constants import *  # noqa: F401, F403
from shared.core.learning.harvester.extractors import (
    _download_binary_limited,
    _http_fetch_text,
    _strip_html_tags,
    _strip_vtt_and_json3_subtitles,
    extract_article_text_from_html,
    extract_tiktok_video_knowledge_text,
    extract_youtube_knowledge_text,
    parse_rss_feed,
)
from shared.core.learning.harvester.runner_mixin import KnowledgeHarvesterRunnerMixin
from shared.core.learning.harvester.scout import (
    _canonicalize_url,
    _extract_tiktok_handle,
    _infer_url_country,
    _is_on_topic_for_channel,
    _parse_str_list,
    _parse_video_timestamp,
    _url_hash,
    _viral_engagement_score,
    compute_relative_viral_score,
    detect_text_language,
    evaluate_competitor_market_fit,
    fetch_tiktok_channel_top_videos,
    is_tiktok_channel_url,
    is_tiktok_url,
    is_tiktok_video_url,
    is_youtube_url,
    rank_competitor_videos,
)
from shared.core.learning.harvester.store_mixin import KnowledgeHarvesterStoreMixin
from shared.core.learning.knowledge_vault import DEFAULT_KNOWLEDGE_DB_PATH, GLOBAL_CHANNEL_ID


class KnowledgeHarvester(KnowledgeHarvesterStoreMixin, KnowledgeHarvesterRunnerMixin):
    """Automated knowledge harvester backed by ``knowledge_vault.db``."""


def run_daily_knowledge_harvest(
    *,
    db_path: str | Path | None = None,
    max_sources: int = 8,
) -> dict[str, Any]:
    """Chạy tự học hàng ngày (RSS / Trends / YouTube / TikTok đối thủ) cho mọi kênh."""
    resolved = _kv.DEFAULT_KNOWLEDGE_DB_PATH if db_path is None else db_path
    harvester = KnowledgeHarvester(db_path=resolved)
    harvester.ensure_default_sources()
    return harvester.harvest_channel(None, max_sources=max_sources)
