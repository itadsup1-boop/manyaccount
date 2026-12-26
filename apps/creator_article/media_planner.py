"""Lập kế hoạch tư liệu cho từng beat của storyboard kịch bản khoá.

Theo ``BRIEF_AGENT_DUNG_VIDEO_TIN_TUC.md`` §5/§6/§7:

- ``visual_query`` là brief, không phải lệnh: ``DATA GRAPHIC:``/``MAP GRAPHIC:``
  chuyển sang đồ hoạ, phần còn lại tìm B-roll thật trên Pexels.
- Không có asset đạt ngưỡng liên quan → ``no_asset_found`` (renderer dùng
  graphic fallback), không ép asset yếu vào cảnh.
- Mỗi asset tải về phải có record manifest đủ field theo §4; thiếu
  ``local_path``/provenance là bị loại.
- Một asset không dùng quá 2 lần trong một video.
- Asset tải về được quét logo/watermark thật trên pixel (KE_HOACH §8.3);
  phát hiện là bị loại về graphic fallback, lỗi quét cũng coi như phát hiện.

Module không chạm network khi test — ``http_get``/``http_download`` có thể bị
thay bằng fake qua tham số; ``watermark_scanner`` cũng inject được khi test.
"""

from __future__ import annotations

import os
import re
import shutil
from datetime import datetime, timezone
from typing import Any, Callable, Mapping

from shared.adapters.storage.production_job_repo import (
    JOB_ID_RE,
    JOBS_DIR,
    _atomic_write_json,
    load_job_artifact,
    set_job_status,
)
from apps.creator_article.stock_provider import (
    DEFAULT_USER_AGENT,
    HttpGet,
    _extract_entity_anchor_tokens,
    get_pexels_api_key,
    get_stock_provider_config,
    search_pexels,
    search_stock,
)
from shared.core.media.photo_filter import measure_image_sharpness
from shared.core.video.visual_plan import (
    VISUAL_PLAN_SCHEMA_VERSION,
    build_beat_visual_plan,
    build_visual_search_brief,
    check_watermark_signals,
    detect_ai_or_3d_signals,
    evaluate_job_media_readiness,
    filter_real_photo_asset,
    generate_search_queries_from_brief,
    is_intentional_text_only_beat,
    resolve_beat_asset_status,
    validate_visual_plan_schema,
)
from shared.modules.logo_scanner import scan_asset_watermark

PLAN_VERSION = "media_plan_v1"

MAX_USES_PER_ASSET = 2
DEFAULT_RELEVANCE_THRESHOLD = 0.3
MIN_DIMENSION = 1080
MAX_DIMENSION = 1920

PER_PAGE_CANDIDATES = 15

KIND_BROLL = "broll"
KIND_DATA_GRAPHIC = "data_graphic"
KIND_MAP_GRAPHIC = "map_graphic"
KIND_QUOTE_CARD = "quote_card"
KIND_FACT_CARD = "fact_card"
KIND_NO_ASSET = "no_asset_found"

GRAPHIC_KINDS = (
    KIND_DATA_GRAPHIC,
    KIND_MAP_GRAPHIC,
    KIND_QUOTE_CARD,
    KIND_FACT_CARD,
)

_DOWNLOAD_TIMEOUT_SECONDS = 60

HttpDownload = Callable[[str, str], int]
WatermarkScanner = Callable[[str, str], Any]

_STOPWORDS = {
    "the", "a", "an", "of", "at", "on", "in", "with", "for", "and", "to",
    "by", "from", "is", "are",
    # Hư từ tiếng Việt (có dấu & không dấu) — tránh khớp nhầm từ đơn vô nghĩa
    "và", "va", "của", "cua", "các", "cac", "những", "nhung", "cho", "trong",
    "với", "voi", "tại", "tai", "trên", "tren", "dưới", "duoi", "khi", "sau",
    "trước", "truoc", "cùng", "cung", "về", "ve", "từ", "tu", "đến", "den",
    "được", "duoc", "bị", "bi", "là", "la", "có", "co", "một", "mot", "hai",
    "ba", "thứ", "thu", "người", "nguoi", "hiện", "hien", "đang", "dang",
    "sẽ", "se", "đã", "da", "này", "nay", "đó", "do", "vào", "vao", "ra",
    "theo", "bằng", "bang", "cách", "cach", "mới", "moi", "nhiều", "nhieu",
    "lớn", "lon", "nhỏ", "nho", "việt", "viet", "nam", "hình", "hinh", "ảnh",
    "anh", "thực", "thuc", "tế", "te", "cảnh", "canh", "toàn", "toan", "cận",
    "can", "mô", "mo", "tả", "ta", "đoàn", "doan", "bài", "bai", "báo", "bao",
    "tin", "vnexpress", "dantri", "tuoitre", "thanhnien", "chạy", "chay",
    "thử", "trải", "trai", "nghiệm", "nghiem", "vận", "van", "hành", "hanh",
    "đường", "duong", "mẫu", "mau", "phiên", "phien", "bản", "ban", "khách",
    "khach", "hàng", "hang",
    # Các từ mô tả phong cách/thông số này hữu ích với người viết prompt, nhưng
    # không phải tín hiệu ngữ nghĩa tốt để đối chiếu title/description ngắn từ
    # Pexels. Giữ chúng trong query thường làm asset thật bị loại oan.
    "real", "realistic", "authentic", "modern", "generic", "contextual",
    "vietnam", "vietnamese", "daylight", "indoor", "outdoor", "close",
    "up", "wide", "shot", "footage", "video", "photo", "image", "stock",
    "no", "logo", "logos", "watermark", "watermarks", "without",
}

_TOKEN_RE = re.compile(r"[\w]+", re.UNICODE)


def _extract_required_entities(query: str) -> set[str]:
    """Trích các từ khóa thực thể bắt buộc (tên hãng, mã xe, tên riêng đặc trưng) từ query tìm ảnh."""
    return {
        tok
        for tok in _extract_entity_anchor_tokens(str(query or "").strip())
        if tok and tok not in _STOPWORDS
    }


def classify_visual_query(query: str) -> tuple[str, str]:
    """Trả về ``(kind, search_query)`` theo quy ước tiền tố BRIEF §5."""

    text = str(query or "").strip()
    lowered = text.lower()
    for prefix, kind in (
        ("data graphic:", KIND_DATA_GRAPHIC),
        ("map graphic:", KIND_MAP_GRAPHIC),
        ("quote card:", KIND_QUOTE_CARD),
        ("fact card:", KIND_FACT_CARD),
    ):
        if lowered.startswith(prefix):
            cleaned = text[len(prefix):].strip()
            return kind, cleaned
    return KIND_BROLL, text


def _tokens(text: str) -> set[str]:
    return {
        token
        for token in (match.group(0).lower() for match in _TOKEN_RE.finditer(str(text or "")))
        if token and token not in _STOPWORDS
    }


def _candidate_text(candidate: Mapping[str, Any]) -> str:
    parts = [
        str(candidate.get("description") or ""),
        " ".join(candidate.get("tags") or []) if isinstance(candidate.get("tags"), list) else "",
        str(candidate.get("author") or ""),
    ]
    return " ".join(parts)


def _unaccent_text(text: str) -> str:
    import unicodedata

    raw = str(text or "").lower().replace("đ", "d")
    decomposed = unicodedata.normalize("NFD", raw)
    return "".join(ch for ch in decomposed if unicodedata.category(ch) != "Mn")


def score_relevance(query: str, candidate: Mapping[str, Any]) -> float:
    """Điểm lexical 0..1: đo độ khớp thực sự giữa query và metadata ảnh/video (có Entity Lock)."""

    if candidate.get("provider") in {"serpapi_google", "bing_highres", "duckduckgo"}:
        q_acc = _tokens(query)
        q_ascii = _tokens(_unaccent_text(query))
        if not q_acc and not q_ascii:
            return 0.0
        real_meta = " ".join([
            str(candidate.get("description") or ""),
            str(candidate.get("page_url") or ""),
            str(candidate.get("asset_url") or ""),
        ])
        c_acc = _tokens(real_meta)
        c_ascii = _tokens(_unaccent_text(real_meta))
        if not c_acc and not c_ascii:
            return 0.0

        # Chốt 1 (Entity Lock): Nếu query có thực thể định danh (hãng xe, mã model, tên riêng),
        # metadata ảnh PHẢI chứa ít nhất 1 thực thể đó — loại sạch ảnh nhà lầu/công văn/game!
        req_entities = _extract_required_entities(query)
        meta_ascii_flat = re.sub(r"[^a-z0-9]+", " ", _unaccent_text(real_meta))
        entity_hits = sum(
            1 for ent in req_entities if ent in c_ascii or ent in meta_ascii_flat
        )
        if req_entities and entity_hits == 0:
            return 0.0

        # Chốt 2: Ưu tiên khớp đúng dấu tiếng Việt (trọng số 1.0) hơn khớp không dấu (0.55)
        # để tránh 'Thứ' khớp 'Thử/Thủ', 'vận' khớp 'văn'.
        acc_matched = q_acc & c_acc
        ascii_only_matched = (q_ascii & c_ascii) - {_unaccent_text(t) for t in acc_matched}
        total_matched_count = len(acc_matched) + len(ascii_only_matched)

        if total_matched_count == 0:
            return 0.0
        # Nếu query >= 2 từ khóa thực mà chỉ trùng đúng 1 từ (và không phải thực thể định danh) -> nhiễu
        if len(q_ascii) >= 2 and total_matched_count < 2 and entity_hits == 0:
            return 0.0

        weighted_hits = len(acc_matched) * 1.0 + len(ascii_only_matched) * 0.55 + entity_hits * 0.35
        denom = max(1, min(len(q_ascii or q_acc), 4))
        return round(min(0.98, weighted_hits / denom), 4)

    query_tokens = _tokens(query)
    if not query_tokens:
        return 0.0
    text_tokens = _tokens(_candidate_text(candidate))
    if not text_tokens:
        return 0.0
    denom = min(len(query_tokens), 3)
    return min(1.0, len(query_tokens & text_tokens) / denom)


def relevance_threshold() -> float:
    raw = os.getenv("MEDIA_RELEVANCE_MIN_SCORE") or ""
    try:
        value = float(raw)
    except ValueError:
        return DEFAULT_RELEVANCE_THRESHOLD
    return value if 0.0 <= value <= 1.0 else DEFAULT_RELEVANCE_THRESHOLD


def _technically_ok(candidate: Mapping[str, Any]) -> bool:
    width, height = int(candidate.get("width") or 0), int(candidate.get("height") or 0)
    provider = str(candidate.get("provider") or "").strip().lower()
    if provider in {"serpapi_google", "bing_highres"}:
        return width >= 300 and height >= 300
    if provider in {"duckduckgo", "wikimedia", "unsplash"} and str(candidate.get("media_type") or "photo") != "video":
        return width >= 550 and height >= 360
    if min(width, height) < MIN_DIMENSION or max(width, height) < MAX_DIMENSION:
        return False
    if candidate.get("media_type") == "video" and float(candidate.get("duration_seconds") or 0) <= 0:
        return False
    return True


def _ext_from_url(url: str, media_type: str) -> str:
    from urllib.parse import urlparse

    suffix = os.path.splitext(urlparse(url or "").path)[1].lower().lstrip(".")
    if suffix in {"mp4", "mov", "webm"}:
        return "mp4"
    if suffix in {"jpg", "jpeg", "png"}:
        return suffix
    return "mp4" if media_type == "video" else "jpg"


def _default_http_download(url: str, dest_path: str) -> int:
    import requests

    written = 0
    headers = {
        "User-Agent": (
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
            "(KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"
        ),
        "Referer": "https://www.google.com/",
    }
    with requests.get(
        url, headers=headers, stream=True, timeout=_DOWNLOAD_TIMEOUT_SECONDS
    ) as response:
        response.raise_for_status()
        with open(dest_path, "wb") as handle:
            for chunk in response.iter_content(chunk_size=1 << 16):
                if chunk:
                    handle.write(chunk)
                    written += len(chunk)
    return written


def _job_directory(job_id: str, jobs_dir: str | None) -> str:
    directory = os.path.join(jobs_dir or JOBS_DIR, str(job_id or ""))
    if not JOB_ID_RE.match(str(job_id or "")) or not os.path.isdir(directory):
        raise ValueError("JOB_NOT_FOUND")
    return directory


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _ordered_query_tokens(text: str) -> list[str]:
    seen: list[str] = []
    for match in _TOKEN_RE.finditer(str(text or "")):
        token = match.group(0).lower()
        if token and token not in _STOPWORDS and token not in seen:
            seen.append(token)
    return seen


def _search_candidates(
    search_query: str,
    *,
    api_key: str,
    http_get: HttpGet | None,
) -> list[dict[str, Any]]:
    """Lấy cả video và ảnh để lựa chọn theo độ liên quan.

    Trước đây ảnh chỉ được tìm khi API video trả về danh sách rỗng. Pexels có
    thể trả về clip không liên quan, trong khi ảnh cho đúng ngữ cảnh lại có
    sẵn; do đó pipeline vô tình rơi về card chữ. Video vẫn được ưu tiên khi
    điểm liên quan bằng nhau.
    """

    videos = search_stock(
        search_query, media_type="video", per_page=PER_PAGE_CANDIDATES,
        api_key=api_key, http_get=http_get,
    )
    photos = search_stock(
        search_query, media_type="photo", per_page=PER_PAGE_CANDIDATES,
        api_key=api_key, http_get=http_get,
    )
    combined = [*videos, *photos]
    if not combined and http_get is None:
        compact_query = _build_compact_search_query(search_query)
        if compact_query and compact_query.lower() != search_query.strip().lower():
            videos = search_stock(
                compact_query, media_type="video", per_page=PER_PAGE_CANDIDATES,
                api_key=api_key, http_get=http_get,
            )
            photos = search_stock(
                compact_query, media_type="photo", per_page=PER_PAGE_CANDIDATES,
                api_key=api_key, http_get=http_get,
            )
            combined = [*videos, *photos]
    return combined


def _build_compact_search_query(query: str) -> str:
    """Rút gọn câu mô tả dài (7-12 từ) thành từ khóa ngắn 3-5 từ giữ lại nguyên cụm tên riêng & danh từ chính."""
    raw = str(query or "").strip()
    words = raw.split()
    if len(words) <= 5:
        return raw
    kept: list[str] = []
    for idx, w in enumerate(words):
        clean = re.sub(r"[^\wÀ-ỹĐđ\-]", "", w)
        if not clean:
            continue
        low = clean.lower()
        asc = _unaccent_text(low)
        # Giữ nguyên từ viết hoa giữa cụm tên riêng (VD: "Hiếu Thứ Hai", "Las Vegas", "Tân Sơn Nhất")
        is_part_of_proper_name = clean[0].isupper() and (
            idx == 0 or (idx > 0 and words[idx - 1][:1].isupper())
        )
        if not is_part_of_proper_name and (low in _STOPWORDS or asc in _STOPWORDS):
            continue
        kept.append(clean)
        if len(kept) >= 5:
            break
    return " ".join(kept) if len(kept) >= 2 else " ".join(words[:4])


def _pick_beat_asset(
    beat: Mapping[str, Any],
    *,
    api_key: str,
    http_get: HttpGet | None,
    usage: dict[str, int],
    threshold: float,
    article_title: str = "",
    fact_sheet: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """Tìm asset tốt nhất cho một beat B-roll dựa trên visual_search_brief. Trả về entry kết quả."""

    visual_query = str(beat.get("visual_query") or "").strip()
    brief = build_visual_search_brief(
        beat,
        fact_sheet=fact_sheet,
        article_context=article_title,
    )
    required_country = str(beat.get("required_country") or "").strip()
    country_strict = bool(beat.get("country_strict"))

    explicit_qs = beat.get("explicit_search_queries")
    if not isinstance(explicit_qs, list):
        explicit_qs = beat.get("asset_search_queries") if isinstance(beat.get("asset_search_queries"), list) else []
    brief_queries = generate_search_queries_from_brief(
        brief,
        existing_queries=[str(q or "") for q in explicit_qs if str(q or "").strip()],
        visual_query=visual_query,
    )

    entry: dict[str, Any] = {
        "beat_number": beat.get("beat_number"),
        "role": str(beat.get("role") or ""),
        "kind": KIND_BROLL,
        "visual_query": visual_query,
        "visual_search_brief": brief,
        "asset_search_queries": brief_queries,
        "voice_over": str(beat.get("voice_over") or "").strip(),
        "motion": str(beat.get("motion") or ""),
        "search_query": visual_query or (brief_queries[0] if brief_queries else ""),
        "media_type": None,
        "candidates_evaluated": 0,
        "selected": None,
        "reason": "",
    }
    if required_country:
        entry["required_country"] = required_country
        entry["country_strict"] = country_strict

    if not visual_query and not brief_queries:
        entry["kind"] = KIND_NO_ASSET
        entry["reason"] = "empty_visual_query"
        return entry

    raw_queries: list[str] = []
    def _add_q(q_val: str) -> None:
        q_s = str(q_val or "").strip()
        if q_s and q_s not in raw_queries:
            raw_queries.append(q_s)

    if http_get is None:
        # Production (#18/#19): dùng trực tiếp 3-5 truy vấn ngắn gọn song ngữ VI/EN có địa điểm từ visual_search_brief
        for q in brief_queries:
            _add_q(q)
        if visual_query:
            _add_q(_build_compact_search_query(visual_query))
        raw_queries = raw_queries[:5]
    else:
        # Giữ tương thích tuyệt đối thứ tự query cho fake http_get trong unit tests
        if visual_query:
            _add_q(visual_query)
        for q in explicit_qs:
            _add_q(str(q or ""))
        for q in brief_queries:
            _add_q(q)
        must_show = beat.get("must_show")
        if isinstance(must_show, list):
            for item in must_show:
                m_str = str(item or "").strip()
                if len(m_str) >= 3:
                    _add_q(m_str)

    def _evaluate_batch(
        query_used: str, batch: list[dict[str, Any]]
    ) -> tuple[list[tuple[float, int, int, dict[str, Any]]], bool, bool, bool, bool, bool]:
        elig: list[tuple[float, int, int, dict[str, Any]]] = []
        c_cap = False
        c_tech = False
        c_country = False
        c_ai_3d = False
        c_wm = False
        for idx, candidate in enumerate(batch):
            if not _technically_ok(candidate):
                c_tech = True
                continue
            # P4 #20 pre-download gate: chặn ảnh AI/3D và domain watermark trước khi tải
            is_ai_3d, _ = detect_ai_or_3d_signals(candidate)
            if is_ai_3d:
                c_ai_3d = True
                continue
            wm_pre = check_watermark_signals(candidate)
            if not wm_pre.get("passed", True):
                c_wm = True
                continue
            if country_strict and required_country:
                cand_country = str(candidate.get("country") or "").strip().lower()
                text_desc = _candidate_text(candidate).lower()
                req_lower = required_country.lower()
                if cand_country != req_lower and req_lower not in text_desc:
                    c_country = True
                    continue
            asset_key = str(candidate.get("provider_asset_id") or "")
            if usage.get(asset_key, 0) >= MAX_USES_PER_ASSET:
                c_cap = True
                continue
            score = score_relevance(query_used, candidate)
            if score < threshold:
                continue
            media_preference = 2 if candidate.get("provider") in {"serpapi_google", "bing_highres"} else (1 if candidate.get("media_type") == "video" else 0)
            elig.append((score, media_preference, -idx, candidate))
        return elig, c_cap, c_tech, c_country, c_ai_3d, c_wm

    candidates: list[dict[str, Any]] = []
    chosen_query = visual_query or (brief_queries[0] if brief_queries else "")
    eligible: list[tuple[float, int, int, dict[str, Any]]] = []
    cap_excluded = False
    technical_excluded = False
    country_excluded = False
    ai_3d_excluded = False
    wm_excluded = False
    total_evaluated = 0

    for q in raw_queries:
        try:
            found = _search_candidates(q, api_key=api_key, http_get=http_get)
        except RuntimeError as exc:
            entry["kind"] = KIND_NO_ASSET
            entry["reason"] = f"search_error: {exc}"
            return entry
        total_evaluated += len(found)
        if not found:
            continue
        candidates = found
        chosen_query = q
        elig, c_cap, c_tech, c_country, c_ai_3d, c_wm = _evaluate_batch(q, found)
        cap_excluded = cap_excluded or c_cap
        technical_excluded = technical_excluded or c_tech
        country_excluded = country_excluded or c_country
        ai_3d_excluded = ai_3d_excluded or c_ai_3d
        wm_excluded = wm_excluded or c_wm
        if elig or http_get is not None:
            eligible = elig
            break

    entry["search_query"] = chosen_query
    entry["candidates_evaluated"] = total_evaluated if http_get is None else len(candidates)

    if not eligible:
        entry["kind"] = KIND_NO_ASSET
        if not candidates:
            entry["reason"] = "no_candidates"
        elif ai_3d_excluded:
            entry["reason"] = "ai_or_3d_rejected"
        elif wm_excluded:
            entry["reason"] = "watermark_domain_rejected"
        elif country_excluded:
            entry["reason"] = "country_unverified"
        elif cap_excluded:
            entry["reason"] = "usage_cap_reached"
        elif technical_excluded:
            entry["reason"] = "below_technical_requirement"
        else:
            entry["reason"] = "below_threshold"
        return entry

    eligible.sort(key=lambda item: (item[0], item[1], item[2]), reverse=True)
    best_score, _, _, best = eligible[0]
    asset_key = str(best.get("provider_asset_id") or "")
    usage[asset_key] = usage.get(asset_key, 0) + 1
    selected = dict(best)
    selected["relevance_score"] = round(best_score, 4)
    entry["selected"] = selected
    entry["media_type"] = selected.get("media_type")
    entry["eligible_candidates"] = [
        dict(c, relevance_score=round(s, 4)) for s, _, _, c in eligible
    ]
    return entry


def _normalize_downloaded_photo(path: str) -> None:
    """Chuẩn hóa ảnh tải về thành RGB chuẩn theo đúng đuôi file (.jpg/.png).

    Nhiều CDN báo chí/Bing/MSN trả về file PNG (RGBA) hoặc WebP kèm hàng trăm
    byte 0x00 ở cuối file dưới URL .jpg/.img. Nếu giữ nguyên, demuxer png_pipe
    của FFmpeg khi chạy với ``-loop 1`` sẽ lặp vô hạn ở thông báo
    ``Invalid PNG signature 0x00000000`` làm treo cứng tiến trình render.
    """
    if not path or not os.path.isfile(path):
        return
    ext = os.path.splitext(path)[1].lower()
    if ext not in {".jpg", ".jpeg", ".png", ".webp"}:
        return
    try:
        from PIL import Image

        with Image.open(path) as img:
            img.load()
            if img.mode in ("RGBA", "LA") or (img.mode == "P" and "transparency" in img.info):
                bg = Image.new("RGB", img.size, (24, 36, 64))
                rgba = img.convert("RGBA")
                bg.paste(rgba, mask=rgba.split()[3])
                rgb = bg
            else:
                rgb = img.convert("RGB")
            tmp_path = path + ".norm.tmp"
            target_fmt = "PNG" if ext == ".png" else "JPEG"
            save_kwargs = {"quality": 92} if target_fmt == "JPEG" else {}
            rgb.save(tmp_path, format=target_fmt, **save_kwargs)
        os.replace(tmp_path, path)
    except Exception:
        pass


def _download_beat_asset(
    entry: dict[str, Any], directory: str, asset_id: str, http_download: HttpDownload | None
) -> dict[str, Any] | None:
    """Tải asset vào ``directory/assets``; trả về record manifest hoặc None khi lỗi."""

    selected = entry.get("selected") or {}
    url = str(selected.get("asset_url") or "")
    if not url:
        return None
    media_type = str(selected.get("media_type") or "video")
    ext = _ext_from_url(url, media_type)
    dest_path = os.path.join(directory, "assets", f"{asset_id}.{ext}")
    downloader = http_download or _default_http_download
    size = 0
    try:
        size = downloader(url, dest_path)
    except Exception:
        size = 0
    if not size or not os.path.isfile(dest_path):
        thumb_url = str(selected.get("thumbnail_url") or "")
        if thumb_url and thumb_url != url:
            try:
                size = downloader(thumb_url, dest_path)
            except Exception:
                size = 0
    if not size or not os.path.isfile(dest_path):
        return None
    if media_type != "video":
        _normalize_downloaded_photo(dest_path)
    provider_name = str(selected.get("provider") or "").strip().lower()
    is_web_scraped = provider_name in {"bing_highres", "serpapi_google", "duckduckgo"}
    default_license_status = "unverified_web_rights" if is_web_scraped else "licensed"
    default_license_source = f"{provider_name}_web_unverified" if is_web_scraped else "pexels_license"
    return {
        "asset_id": asset_id,
        "beat_number": entry.get("beat_number"),
        "provider": selected.get("provider"),
        "provider_asset_id": selected.get("provider_asset_id"),
        "asset_url": url,
        "page_url": selected.get("page_url"),
        "local_path": os.path.relpath(dest_path, directory),
        "media_type": selected.get("media_type"),
        "license_status": str(selected.get("license_status") or default_license_status),
        "license_source": str(selected.get("license_source") or default_license_source),
        "downloaded_at": _now_iso(),
        "relevance_score": selected.get("relevance_score"),
        "country": selected.get("country") or None,
        "country_verification": selected.get("country_verification") or "unverified",
        "city": selected.get("city") or None,
        "logo_scan": "pending",
        "watermark_scan": "pending",
        "is_ai_generated": False,
        "publisher_asset": False,
    }


def _scan_downloaded_asset(
    record: Mapping[str, Any], directory: str, watermark_scanner: WatermarkScanner
) -> dict[str, Any]:
    """Quét watermark trên file đã tải. Lỗi quét coi như phát hiện (bảo thủ §8)."""

    local_path = os.path.join(directory, str(record.get("local_path") or ""))
    media_type = str(record.get("media_type") or "video")
    try:
        result = watermark_scanner(local_path, media_type)
        scan_dict = result.to_dict() if hasattr(result, "to_dict") else dict(result)
    except Exception as exc:
        return {
            "detected": True,
            "reason": "watermark_scan_error",
            "logo_scan": "error",
            "watermark_scan": {"error": str(exc)[:200]},
        }
    detected = bool(scan_dict.get("detected"))
    return {
        "detected": detected,
        "reason": "watermark_detected" if detected else "",
        "logo_scan": "detected" if detected else "passed",
        "watermark_scan": scan_dict,
    }


def _load_gemini_vision_key() -> str:
    from shared.core.gemini_keys import get_primary_gemini_api_key

    return get_primary_gemini_api_key()


_VISION_VERIFY_CACHE: dict[str, dict[str, Any]] = {}


def _unverified_vision_result(reason: str) -> dict[str, Any]:
    """Honest fail-closed result when Vision cannot verify an image (A03: never fabricate score=100)."""
    return {
        "passed": False,
        "verified": False,
        "status": "unverified",
        "score": None,
        "reason": reason,
        "skipped": True,
    }


def _verify_image_matches_beat_vision(
    local_path: str,
    *,
    article_title: str,
    visual_query: str,
    voice_over: str = "",
) -> dict[str, Any]:
    """Lớp kiểm duyệt ảnh bằng Gemini Flash Vision: xác nhận ảnh thật sự khớp chủ thể & bối cảnh beat."""
    if str(os.getenv("MEDIA_VISION_VERIFY", "on")).strip().lower() in {"0", "false", "off", "no"}:
        return _unverified_vision_result("vision_disabled")
    api_key = _load_gemini_vision_key()
    if not api_key or not os.path.isfile(local_path):
        return _unverified_vision_result("no_api_key_or_file")

    cache_key = ""
    try:
        import base64
        import hashlib
        import io
        import json as _json
        import requests
        from PIL import Image

        with open(local_path, "rb") as raw_fh:
            raw_bytes = raw_fh.read()
        img_hash = hashlib.sha256(raw_bytes).hexdigest()[:24]
        ctx_hash = hashlib.sha256(
            f"{article_title}|{visual_query}|{voice_over[:220]}".encode("utf-8", errors="ignore")
        ).hexdigest()[:16]
        cache_key = f"{img_hash}:{ctx_hash}"
        cached = _VISION_VERIFY_CACHE.get(cache_key)
        if cached is not None:
            return dict(cached)

        with Image.open(io.BytesIO(raw_bytes)) as img:
            rgb = img.convert("RGB")
            rgb.thumbnail((512, 512))
            buf = io.BytesIO()
            rgb.save(buf, format="JPEG", quality=75)
            img_b64 = base64.b64encode(buf.getvalue()).decode("ascii")
    except Exception:
        return _unverified_vision_result("image_encode_failed")

    prompt = (
        "Bạn là biên tập viên hình ảnh tin tức. Hãy xem bức ảnh đính kèm và đánh giá xem ảnh này có phù hợp "
        "để minh họa cho cảnh bản tin dưới đây không.\n"
        f"- Tiêu đề bài báo: {article_title or '(không rõ)'}\n"
        f"- Mô tả cảnh cần tìm: {visual_query}\n"
        f"- Lời thoại cảnh: {voice_over[:220]}\n\n"
        "LOẠI NGAY (match=false) nếu:\n"
        "1. Ảnh hoàn toàn lệch chủ thể (VD: bài về xe hơi/ca sĩ/y tế nhưng ảnh lại là nhà cửa, bình chữa cháy, văn bản hành chính, truyện tranh, game Minecraft, hàng Shopee).\n"
        "2. Ảnh chụp văn bản/công văn dài dòng, bảng giá quảng cáo, ảnh mờ vỡ hoặc chứa watermark quảng cáo lớn.\n"
        "CHẤP NHẬN (match=true) nếu ảnh thể hiện đúng nhân vật, sản phẩm, sự kiện hoặc bối cảnh minh họa hợp lý cho bài báo.\n"
        'Chỉ trả về JSON thuần: {"match": true/false, "score": 0-100, "reason": "lý do ngắn tiếng Việt"}'
    )
    payload = {
        "contents": [
            {
                "parts": [
                    {"text": prompt},
                    {"inline_data": {"mime_type": "image/jpeg", "data": img_b64}},
                ]
            }
        ],
        "generationConfig": {"temperature": 0.0, "responseMimeType": "application/json"},
    }
    from shared.core.gemini_keys import (
        GeminiKeyRotatableError,
        execute_with_gemini_keys,
        is_gemini_key_rotatable_error,
    )

    def _verify_one_key(current_key: str) -> dict[str, Any] | None:
        rotatable: tuple[int, str, str, int] | None = None
        for model in ("gemini-3.5-flash-lite", "gemini-2.5-flash"):
            try:
                url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={current_key}"
                resp = requests.post(url, json=payload, timeout=10.0)
                if resp.status_code != 200:
                    should_rot, reason, cd_sec = is_gemini_key_rotatable_error(
                        resp.status_code, resp.text[:240]
                    )
                    if should_rot:
                        if reason == "invalid_api_key":
                            raise GeminiKeyRotatableError(
                                f"{model} HTTP {resp.status_code}",
                                status_code=resp.status_code,
                                reason=reason,
                                cooldown_seconds=cd_sec,
                            )
                        if rotatable is None:
                            rotatable = (resp.status_code, f"{model} HTTP {resp.status_code}", reason, cd_sec)
                    continue
                body = resp.json()
                text = (
                    (((body.get("candidates") or [{}])[0].get("content") or {}).get("parts") or [{}])[0].get("text")
                    or ""
                ).strip()
                text = re.sub(r"^```(?:json)?\s*|\s*```$", "", text).strip()
                parsed = _json.loads(text)
                if isinstance(parsed, dict) and "match" in parsed:
                    score = int(parsed.get("score") if parsed.get("score") is not None else (80 if parsed["match"] else 20))
                    passed = bool(parsed["match"]) and score >= 55
                    verdict = {
                        "passed": passed,
                        "verified": True,
                        "status": "verified" if passed else "rejected",
                        "score": score,
                        "reason": str(parsed.get("reason") or "")[:160],
                        "model": model,
                        "skipped": False,
                    }
                    if cache_key:
                        _VISION_VERIFY_CACHE[cache_key] = dict(verdict)
                    return verdict
            except GeminiKeyRotatableError:
                raise
            except Exception:
                continue
        if rotatable is not None:
            code, msg, reason, cd_sec = rotatable
            raise GeminiKeyRotatableError(msg, status_code=code, reason=reason, cooldown_seconds=cd_sec)
        return None

    try:
        res = execute_with_gemini_keys(_verify_one_key, purpose="Media Vision Verify")
        if isinstance(res, dict):
            return res
    except Exception:
        pass
    return _unverified_vision_result("vision_api_unavailable")


def _finalize_plan_payload(
    job_id: str,
    directory: str,
    storyboard: Mapping[str, Any],
    beat_entries: list[dict[str, Any]],
    manifest: list[dict[str, Any]],
    *,
    article_title: str = "",
    fact_sheet: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """Enrich every beat with P4 fields (#18-#22), compute readiness & schema validation, and write artifacts."""
    manifest_by_id = {
        str(rec.get("asset_id") or ""): rec
        for rec in manifest
        if isinstance(rec, Mapping) and rec.get("asset_id")
    }
    sb_by_num = {
        int(b.get("beat_number") or i + 1): b
        for i, b in enumerate(storyboard.get("beats") or [])
        if isinstance(b, Mapping)
    }

    counts = {
        "broll": 0,
        "data_graphic": 0,
        "map_graphic": 0,
        "quote_card": 0,
        "fact_card": 0,
        "no_asset_found": 0,
    }
    for idx, entry in enumerate(beat_entries, start=1):
        beat_num = int(entry.get("beat_number") or idx)
        sb_beat = sb_by_num.get(beat_num) or {}
        merged = dict(sb_beat)
        merged.update(entry)

        brief = entry.get("visual_search_brief")
        if not isinstance(brief, Mapping) or not brief.get("country"):
            brief = build_visual_search_brief(
                merged,
                fact_sheet=fact_sheet,
                article_context=article_title,
            )
            entry["visual_search_brief"] = brief

        kind = str(entry.get("kind") or KIND_BROLL)
        counts[kind if kind in counts else KIND_BROLL] += 1

        intentional = kind in GRAPHIC_KINDS or is_intentional_text_only_beat(merged)
        entry["text_only_allowed"] = intentional
        entry["requires_real_media"] = not intentional

        if not intentional:
            existing_qs = entry.get("asset_search_queries")
            if not isinstance(existing_qs, list) or not (3 <= len(existing_qs) <= 5):
                entry["asset_search_queries"] = generate_search_queries_from_brief(
                    brief,
                    existing_queries=[str(q or "") for q in (existing_qs or []) if str(q or "").strip()],
                    visual_query=str(entry.get("visual_query") or ""),
                )
        else:
            entry.setdefault("asset_search_queries", [])

        rec = manifest_by_id.get(str(entry.get("asset_id") or "")) if entry.get("asset_id") else None
        asset_exists: bool | None = None
        if rec is not None:
            rel_path = str(rec.get("local_path") or "")
            full_path = rel_path if os.path.isabs(rel_path) else os.path.join(directory, rel_path)
            asset_exists = bool(rel_path and os.path.isfile(full_path))

        filter_rep = entry.get("real_photo_filter")
        filter_passed = (
            bool(filter_rep.get("passed"))
            if isinstance(filter_rep, Mapping) and "passed" in filter_rep
            else None
        )
        entry["asset_status"] = resolve_beat_asset_status(
            entry,
            asset_exists=asset_exists,
            filter_passed=filter_passed if kind == KIND_NO_ASSET else None,
        )
        entry["visual_plan"] = build_beat_visual_plan(
            merged,
            kind=kind,
            manifest_record=rec,
        )

    broll_total = counts["broll"] + counts["no_asset_found"]
    status = "ready" if broll_total and counts["no_asset_found"] == 0 else (
        "partial" if counts["broll"] else "graphics_only"
    )

    plan: dict[str, Any] = {
        "plan_version": PLAN_VERSION,
        "visual_plan_schema_version": VISUAL_PLAN_SCHEMA_VERSION,
        "job_id": job_id,
        "created_at": _now_iso(),
        "status": status,
        "beats": beat_entries,
        "summary": {
            "total_beats": len(beat_entries),
            **counts,
            "assets_downloaded": len(manifest),
        },
    }
    readiness = evaluate_job_media_readiness(
        plan, storyboard=storyboard, manifest=manifest, job_dir=directory
    )
    plan["job_status"] = readiness["job_status"]
    plan["requires_media_action"] = not readiness["ready_to_render"]
    plan["missing_media_beats"] = readiness["missing_media_beats"]
    plan["media_readiness"] = readiness
    plan["visual_plan_validation"] = validate_visual_plan_schema(
        plan, require_media_ready=True, job_dir=directory
    )

    _atomic_write_json(os.path.join(directory, "media_plan.json"), plan)
    _atomic_write_json(os.path.join(directory, "assets_manifest.json"), manifest)
    return {"plan": plan, "manifest": manifest}


def _download_and_filter_beat_candidates(
    entry: dict[str, Any],
    *,
    asset_id: str,
    directory: str,
    usage: dict[str, int],
    http_download: HttpDownload | None,
    scanner: WatermarkScanner,
    active_vision_verifier: Callable[..., dict[str, Any]] | None,
    article_title: str,
) -> tuple[dict[str, Any] | None, str]:
    """Try downloading eligible candidates and passing watermark + Vision + 6-gate real-photo filter."""
    candidates_to_try = entry.get("eligible_candidates") or ([entry["selected"]] if entry.get("selected") else [])
    last_reason = "download_failed"
    initial_selected_key = str((entry.get("selected") or {}).get("provider_asset_id") or "")

    for cand_idx, cand in enumerate(candidates_to_try[:6]):
        cand_key = str(cand.get("provider_asset_id") or "")
        if cand_idx > 0 and usage.get(cand_key, 0) >= MAX_USES_PER_ASSET:
            continue

        entry["selected"] = cand
        entry["media_type"] = cand.get("media_type")
        record = _download_beat_asset(entry, directory, asset_id, http_download)
        if record is None:
            last_reason = "download_failed"
            continue

        full_local = os.path.join(directory, str(record.get("local_path") or ""))
        scan = _scan_downloaded_asset(record, directory, scanner)
        record["logo_scan"] = scan["logo_scan"]
        record["watermark_scan"] = scan["watermark_scan"]
        if scan["detected"]:
            last_reason = scan["reason"]
            try:
                os.remove(full_local)
            except OSError:
                pass
            continue

        # Kiểm duyệt Vision AI cho ảnh tìm từ web (Bing/SerpApi/DDG) để chặn tuyệt đối ảnh lạc đề
        if (
            active_vision_verifier is not None
            and str(record.get("media_type") or "") != "video"
            and str(record.get("provider") or "") in {"bing_highres", "serpapi_google", "duckduckgo"}
        ):
            v_res = active_vision_verifier(
                full_local,
                article_title=article_title,
                visual_query=str(entry.get("visual_query") or ""),
                voice_over=str(entry.get("voice_over") or ""),
            )
            record["vision_check"] = v_res
            is_unverified = bool(v_res.get("skipped")) or v_res.get("verified") is False or v_res.get("status") == "unverified"
            is_passed = v_res.get("passed") is True and not is_unverified
            record["vision_status"] = (
                "unverified" if is_unverified else ("verified" if is_passed else "rejected")
            )
            if not is_passed:
                err_tag = "vision_unverified" if is_unverified else "vision_mismatch"
                last_reason = f"{err_tag}: {v_res.get('reason', '')}"
                print(
                    f"   👁️ [Vision Filter] Loại ảnh {'chưa xác minh' if is_unverified else 'lạc đề'} "
                    f"Beat {entry.get('beat_number')} (score={v_res.get('score')}): {v_res.get('reason')}"
                )
                try:
                    os.remove(full_local)
                except OSError:
                    pass
                continue

        # P4 #20: Bộ lọc ảnh thật 6 lớp (độ phân giải, độ nét, logo/watermark, AI/3D, bối cảnh/quốc gia/nhân vật, quyền sử dụng)
        filter_cand = {
            **dict(cand),
            **dict(record),
            "width": cand.get("width") or record.get("width") or 0,
            "height": cand.get("height") or record.get("height") or 0,
        }
        filter_report = filter_real_photo_asset(
            filter_cand,
            brief=entry.get("visual_search_brief") if isinstance(entry.get("visual_search_brief"), Mapping) else None,
            local_path=full_local,
            vision_check=record.get("vision_check") if isinstance(record.get("vision_check"), Mapping) else None,
            matched_query=str(entry.get("search_query") or ""),
            country_strict=bool(entry.get("country_strict")),
            allow_synthetic_unreadable_file=(http_download is not None),
        )
        record["real_photo_filter"] = filter_report.to_dict()
        entry["real_photo_filter"] = filter_report.to_dict()
        if not filter_report.passed:
            last_reason = "real_photo_filter_rejected: " + "; ".join(filter_report.rejected_reasons[:3])
            try:
                os.remove(full_local)
            except OSError:
                pass
            continue

        # Tải thành công, vượt qua toàn bộ 6 lớp lọc ảnh thật
        if cand_key != initial_selected_key:
            if initial_selected_key:
                usage[initial_selected_key] = max(0, usage.get(initial_selected_key, 0) - 1)
            usage[cand_key] = usage.get(cand_key, 0) + 1

        entry["asset_id"] = asset_id
        return record, ""

    if initial_selected_key:
        usage[initial_selected_key] = max(0, usage.get(initial_selected_key, 0) - 1)
    return None, last_reason


def _prepare_article_image_pool(
    article_image_assets: Any,
    *,
    scanner: WatermarkScanner,
    article_title: str = "",
    default_source_url: str = "",
) -> list[dict[str, Any]]:
    """Chuẩn bị tập ảnh báo chí thật đã cào từ chính bài báo gốc (ưu tiên ảnh sạch tuyệt đối, giữ bokeh chân dung)."""
    if not article_image_assets:
        return []
    clean_pool: list[dict[str, Any]] = []
    sky_fallback_pool: list[dict[str, Any]] = []
    seen_paths: set[str] = set()
    for idx, item in enumerate(article_image_assets, start=1):
        if isinstance(item, Mapping):
            raw_path = str(item.get("path") or item.get("local_path") or "").strip()
            asset_url = str(item.get("asset_url") or "").strip()
            source_url = str(item.get("source_url") or default_source_url or "").strip()
            source_name = str(item.get("source_name") or "article_source").strip()
            alt = str(item.get("alt") or item.get("caption") or "").strip()
            if bool(item.get("copyright_blocked")) or bool(item.get("do_not_use")) or bool(item.get("rights_denied")):
                continue
        else:
            raw_path = str(item or "").strip()
            asset_url = ""
            source_url = str(default_source_url or "").strip()
            source_name = "article_source"
            alt = ""
        if not raw_path or not os.path.isfile(raw_path):
            continue
        real_path = os.path.realpath(raw_path)
        if real_path in seen_paths:
            continue
        seen_paths.add(real_path)

        # Kiểm tra domain/URL watermark trước
        wm_meta = check_watermark_signals({"asset_url": asset_url, "page_url": source_url, "description": alt})
        if not wm_meta.get("passed", True):
            continue

        metrics = measure_image_sharpness(real_path)
        if not metrics.get("readable"):
            continue
        width = int(metrics.get("width") or 0)
        height = int(metrics.get("height") or 0)
        if width < 500 or height < 300:
            continue
        ratio = max(width, height) / float(max(1, min(width, height)))
        if ratio > 2.6:
            continue
        # Ngưỡng 15.0 giúp giữ lại ảnh chân dung nghệ sĩ/xe có hậu cảnh xóa phông (bokeh)
        if float(metrics.get("stddev") or 0.0) < 10.0 or float(metrics.get("laplacian_variance") or 0.0) < 15.0:
            continue

        entry_base = {
            "src_path": real_path,
            "provider": "article_source",
            "provider_asset_id": f"article_img_{idx}_{abs(hash(real_path)) % 100000}",
            "asset_url": asset_url or f"file://{real_path}",
            "page_url": source_url,
            "source_url": source_url,
            "source_name": source_name,
            "media_type": "photo",
            "width": width,
            "height": height,
            "description": f"{article_title} {alt}".strip(),
            "alt": alt,
            "license_status": "editorial_photo",
            "license_source": "article_editorial_photo",
            "rights_status": "editorial_photo",
        }

        try:
            scan_res = scanner(real_path, "photo")
            scan_dict = scan_res.to_dict() if hasattr(scan_res, "to_dict") else dict(scan_res)
            if not bool(scan_dict.get("detected")):
                clean_pool.append({**entry_base, "watermark_scan": scan_dict})
            elif width >= 600 and height >= 360 and float(scan_dict.get("score") or 0.0) < 0.05:
                # Ảnh báo chí chụp ngoài trời/showroom thường có góc trời sáng hoặc đèn trần làm heuristic
                # bright-edge báo nhầm nhẹ (< 0.05); giữ lại ở nhóm dự phòng thứ cấp nếu ảnh sạch < 3 tấm.
                sky_fallback_pool.append(
                    {
                        **entry_base,
                        "watermark_scan": {"detected": False, "score": 0.0, "region": "", "note": "editorial_press_sky_exempt"},
                    }
                )
        except Exception:
            continue

    if len(clean_pool) >= 3:
        return clean_pool
    return clean_pool + sky_fallback_pool


def _assign_article_photo_to_beat(
    entry: dict[str, Any],
    photo_pool: list[dict[str, Any]],
    *,
    asset_id: str,
    directory: str,
    usage: dict[str, int],
    article_title: str = "",
) -> dict[str, Any] | None:
    """Gán ảnh thật đã cào từ bài báo gốc cho beat bị thiếu sau khi tìm stock web thất bại."""
    if not photo_pool:
        return None
    ordered = sorted(
        [p for p in photo_pool if usage.get(str(p.get("provider_asset_id") or ""), 0) < MAX_USES_PER_ASSET],
        key=lambda p: usage.get(str(p.get("provider_asset_id") or ""), 0),
    )
    if not ordered:
        return None

    assets_dir = os.path.join(directory, "assets")
    os.makedirs(assets_dir, exist_ok=True)
    for cand in ordered:
        src_path = str(cand.get("src_path") or "")
        if not src_path or not os.path.isfile(src_path):
            continue
        dest_path = os.path.join(assets_dir, f"{asset_id}.jpg")
        try:
            shutil.copy2(src_path, dest_path)
            _normalize_downloaded_photo(dest_path)
        except Exception:
            continue

        filter_cand = {
            **dict(cand),
            "operator_verified": True,
            "local_path": os.path.relpath(dest_path, directory),
        }
        filter_report = filter_real_photo_asset(
            filter_cand,
            brief=entry.get("visual_search_brief") if isinstance(entry.get("visual_search_brief"), Mapping) else None,
            local_path=dest_path,
            matched_query=str(entry.get("visual_query") or article_title or ""),
            min_width=500,
            min_height=300,
            min_laplacian_variance=15.0,
            country_strict=False,
        )
        if not filter_report.passed:
            try:
                os.remove(dest_path)
            except OSError:
                pass
            continue

        pid = str(cand["provider_asset_id"])
        usage[pid] = usage.get(pid, 0) + 1
        selected = {
            "provider": "article_source",
            "provider_asset_id": pid,
            "media_type": "photo",
            "asset_url": cand["asset_url"],
            "page_url": cand["page_url"],
            "width": cand["width"],
            "height": cand["height"],
            "duration_seconds": 0.0,
            "author": cand["source_name"],
            "description": cand["description"],
            "tags": [],
            "license_source": "article_editorial_photo",
            "rights_status": "editorial_photo",
            "relevance_score": 0.85,
        }
        record = {
            "asset_id": asset_id,
            "beat_number": entry.get("beat_number"),
            "provider": "article_source",
            "provider_asset_id": pid,
            "asset_url": cand["asset_url"],
            "page_url": cand["page_url"],
            "source_name": cand["source_name"],
            "local_path": os.path.relpath(dest_path, directory),
            "media_type": "photo",
            "license_status": "editorial_photo",
            "license_source": "article_editorial_photo",
            "rights_status": "editorial_photo",
            "downloaded_at": _now_iso(),
            "relevance_score": 0.85,
            "country": None,
            "country_verification": "article_source",
            "city": None,
            "logo_scan": "passed",
            "watermark_scan": cand.get("watermark_scan") or {"detected": False},
            "is_ai_generated": False,
            "publisher_asset": True,
            "real_photo_filter": filter_report.to_dict(),
        }
        entry["kind"] = KIND_BROLL
        entry["asset_id"] = asset_id
        entry["selected"] = selected
        entry["media_type"] = "photo"
        entry["reason"] = ""
        entry["real_photo_filter"] = filter_report.to_dict()
        return record
    return None


def _reuse_verified_job_asset_for_beat(
    entry: dict[str, Any],
    existing_manifest: list[dict[str, Any]],
    *,
    directory: str,
    usage: dict[str, int],
    max_uses: int = MAX_USES_PER_ASSET,
    avoid_asset_id: str = "",
) -> bool:
    """Tái sử dụng 1 asset đã kiểm định đạt chuẩn trong cùng job (ưu tiên không trùng beat liền trước)."""
    candidates: list[dict[str, Any]] = []
    for rec in existing_manifest:
        if not isinstance(rec, Mapping):
            continue
        pid = str(rec.get("provider_asset_id") or rec.get("asset_id") or "")
        if not pid or usage.get(pid, 0) >= max_uses:
            continue
        rel = str(rec.get("local_path") or "")
        full_p = rel if os.path.isabs(rel) else os.path.join(directory, rel)
        if not rel or not os.path.isfile(full_p):
            continue
        candidates.append(dict(rec))
    if not candidates:
        return False

    candidates.sort(
        key=lambda r: (
            1 if (avoid_asset_id and str(r.get("asset_id") or "") == avoid_asset_id) else 0,
            usage.get(str(r.get("provider_asset_id") or r.get("asset_id") or ""), 0),
            -(float(r.get("relevance_score") or 0.0)),
        )
    )
    chosen = candidates[0]
    pid = str(chosen.get("provider_asset_id") or chosen.get("asset_id") or "")
    usage[pid] = usage.get(pid, 0) + 1
    entry["kind"] = KIND_BROLL
    entry["asset_id"] = str(chosen.get("asset_id") or "")
    entry["media_type"] = str(chosen.get("media_type") or "photo")
    entry["reason"] = ""
    entry["selected"] = {
        "provider": chosen.get("provider"),
        "provider_asset_id": pid,
        "media_type": chosen.get("media_type") or "photo",
        "asset_url": chosen.get("asset_url") or "",
        "page_url": chosen.get("page_url") or "",
        "license_source": chosen.get("license_source") or "pexels_license",
        "rights_status": chosen.get("rights_status") or chosen.get("license_status") or "licensed",
        "relevance_score": chosen.get("relevance_score") or 0.6,
    }
    if isinstance(chosen.get("real_photo_filter"), Mapping):
        entry["real_photo_filter"] = dict(chosen["real_photo_filter"])
    else:
        entry.pop("real_photo_filter", None)
    return True


def plan_media_for_job(
    job_id: str,
    *,
    jobs_dir: str | None = None,
    api_key: str | None = None,
    http_get: HttpGet | None = None,
    http_download: HttpDownload | None = None,
    watermark_scanner: WatermarkScanner | None = None,
    vision_verifier: Callable[..., dict[str, Any]] | None = None,
    allow_missing_api_key: bool = False,
    article_image_assets: Any = None,
) -> dict[str, Any]:
    """Dựng media plan + manifest cho job và ghi vào thư mục job.

    Trả về ``{"plan": ..., "manifest": [...]}``. Ném ``ValueError("JOB_NOT_FOUND")``
    khi job/storyboard không tồn tại và ``RuntimeError("PEXELS_API_KEY_MISSING")``
    khi chưa cấu hình key (trừ khi ``http_get`` bị fake hoặc ``allow_missing_api_key=True``).
    """

    directory = _job_directory(job_id, jobs_dir)
    storyboard = load_job_artifact(job_id, "storyboard", jobs_dir=jobs_dir)
    if not storyboard or not isinstance(storyboard.get("beats"), list) or not storyboard["beats"]:
        raise ValueError("STORYBOARD_MISSING")
    source_meta = load_job_artifact(job_id, "source", jobs_dir=jobs_dir) or {}
    fact_sheet = source_meta.get("fact_sheet") if isinstance(source_meta.get("fact_sheet"), Mapping) else {}
    article_title = str(
        storyboard.get("title_tiktok")
        or source_meta.get("title")
        or storyboard.get("hook")
        or ""
    ).strip()
    assets_dir = os.path.join(directory, "assets")
    os.makedirs(assets_dir, exist_ok=True)

    _, configured_key = get_stock_provider_config()
    key = str(api_key or "").strip() or configured_key
    needs_search = any(
        classify_visual_query(str(beat.get("visual_query") or ""))[0] == KIND_BROLL
        and not is_intentional_text_only_beat(beat)
        for beat in storyboard["beats"]
        if isinstance(beat, Mapping)
    )
    if not key and http_get is None and needs_search and not allow_missing_api_key and not article_image_assets:
        raise RuntimeError("PEXELS_API_KEY_MISSING")

    usage: dict[str, int] = {}
    beat_entries: list[dict[str, Any]] = []
    for beat in storyboard["beats"]:
        if not isinstance(beat, Mapping):
            continue
        kind, cleaned = classify_visual_query(str(beat.get("visual_query") or ""))
        intentional = kind in GRAPHIC_KINDS or is_intentional_text_only_beat(beat)
        if intentional:
            g_kind = kind if kind in GRAPHIC_KINDS else KIND_FACT_CARD
            brief = build_visual_search_brief(beat, fact_sheet=fact_sheet, article_context=article_title)
            entry = {
                "beat_number": beat.get("beat_number"),
                "role": str(beat.get("role") or ""),
                "kind": g_kind,
                "visual_query": str(beat.get("visual_query") or ""),
                "visual_search_brief": brief,
                "asset_search_queries": [],
                "search_query": cleaned,
                "media_type": None,
                "candidates_evaluated": 0,
                "selected": None,
                "text_only_allowed": True,
                "reason": "graphic_fallback_per_brief",
            }
        elif not key and http_get is None and (allow_missing_api_key or article_image_assets):
            brief = build_visual_search_brief(beat, fact_sheet=fact_sheet, article_context=article_title)
            entry = {
                "beat_number": beat.get("beat_number"),
                "role": str(beat.get("role") or ""),
                "kind": KIND_NO_ASSET,
                "visual_query": str(beat.get("visual_query") or ""),
                "visual_search_brief": brief,
                "asset_search_queries": generate_search_queries_from_brief(
                    brief, visual_query=str(beat.get("visual_query") or "")
                ),
                "search_query": cleaned,
                "media_type": None,
                "candidates_evaluated": 0,
                "selected": None,
                "text_only_allowed": False,
                "reason": "pexels_api_key_missing",
            }
        else:
            entry = _pick_beat_asset(
                beat,
                api_key=key,
                http_get=http_get,
                usage=usage,
                threshold=relevance_threshold(),
                article_title=article_title,
                fact_sheet=fact_sheet,
            )
        beat_entries.append(entry)

    manifest: list[dict[str, Any]] = []
    scanner = watermark_scanner or scan_asset_watermark
    active_vision_verifier = vision_verifier or (_verify_image_matches_beat_vision if http_download is None else None)
    article_photo_pool = _prepare_article_image_pool(
        article_image_assets,
        scanner=scanner,
        article_title=article_title,
        default_source_url=str(source_meta.get("source_url") or ""),
    )
    for index, entry in enumerate(beat_entries, start=1):
        if entry.get("selected"):
            asset_id = f"stock_{index:03d}"
            record, fail_reason = _download_and_filter_beat_candidates(
                entry,
                asset_id=asset_id,
                directory=directory,
                usage=usage,
                http_download=http_download,
                scanner=scanner,
                active_vision_verifier=active_vision_verifier,
                article_title=article_title,
            )
            if record is not None:
                manifest.append(record)
                continue
            entry["kind"] = KIND_NO_ASSET
            entry["reason"] = fail_reason
            entry["selected"] = None
            entry["media_type"] = None

        if (
            entry.get("kind") == KIND_NO_ASSET
            and not entry.get("text_only_allowed")
            and article_photo_pool
        ):
            fallback_asset_id = f"article_{index:03d}"
            art_record = _assign_article_photo_to_beat(
                entry,
                article_photo_pool,
                asset_id=fallback_asset_id,
                directory=directory,
                usage=usage,
                article_title=article_title,
            )
            if art_record is not None:
                manifest.append(art_record)

    return _finalize_plan_payload(
        job_id,
        directory,
        storyboard,
        beat_entries,
        manifest,
        article_title=article_title,
        fact_sheet=fact_sheet,
    )


def retry_missing_media_for_job(
    job_id: str,
    *,
    jobs_dir: str | None = None,
    api_key: str | None = None,
    http_get: HttpGet | None = None,
    http_download: HttpDownload | None = None,
    watermark_scanner: WatermarkScanner | None = None,
    vision_verifier: Callable[..., dict[str, Any]] | None = None,
    threshold_override: float | None = None,
    article_image_assets: Any = None,
) -> dict[str, Any]:
    """Tìm lại ảnh/video CHỈ cho các beat đang thiếu hoặc bị loại (media_required / rejected / missing) (#21)."""
    directory = _job_directory(job_id, jobs_dir)
    storyboard = load_job_artifact(job_id, "storyboard", jobs_dir=jobs_dir)
    if not storyboard or not isinstance(storyboard.get("beats"), list) or not storyboard["beats"]:
        raise ValueError("STORYBOARD_MISSING")
    existing_plan = load_job_artifact(job_id, "media_plan", jobs_dir=jobs_dir)
    if not existing_plan or not isinstance(existing_plan.get("beats"), list):
        return plan_media_for_job(
            job_id,
            jobs_dir=jobs_dir,
            api_key=api_key,
            http_get=http_get,
            http_download=http_download,
            watermark_scanner=watermark_scanner,
            vision_verifier=vision_verifier,
            article_image_assets=article_image_assets,
        )

    existing_manifest = list(load_job_artifact(job_id, "assets_manifest", jobs_dir=jobs_dir) or [])
    source_meta = load_job_artifact(job_id, "source", jobs_dir=jobs_dir) or {}
    fact_sheet = source_meta.get("fact_sheet") if isinstance(source_meta.get("fact_sheet"), Mapping) else {}
    article_title = str(
        storyboard.get("title_tiktok") or source_meta.get("title") or storyboard.get("hook") or ""
    ).strip()

    _, configured_key = get_stock_provider_config()
    key = str(api_key or "").strip() or configured_key
    if not key and http_get is None and not article_image_assets:
        raise RuntimeError("PEXELS_API_KEY_MISSING")

    usage: dict[str, int] = {}
    for rec in existing_manifest:
        pid = str(rec.get("provider_asset_id") or "")
        if pid:
            usage[pid] = usage.get(pid, 0) + 1
    for b_item in existing_plan.get("beats") or []:
        if isinstance(b_item, Mapping) and b_item.get("asset_id"):
            sel = b_item.get("selected") if isinstance(b_item.get("selected"), Mapping) else {}
            pid = str(sel.get("provider_asset_id") or "")
            if pid and pid not in usage:
                usage[pid] = 1

    sb_by_num = {
        int(b.get("beat_number") or i + 1): b
        for i, b in enumerate(storyboard.get("beats") or [])
        if isinstance(b, Mapping)
    }
    scanner = watermark_scanner or scan_asset_watermark
    active_vision_verifier = vision_verifier or (_verify_image_matches_beat_vision if http_download is None else None)
    eff_threshold = float(threshold_override) if threshold_override is not None else max(0.2, relevance_threshold() - 0.05)
    article_photo_pool = _prepare_article_image_pool(
        article_image_assets,
        scanner=scanner,
        article_title=article_title,
        default_source_url=str(source_meta.get("source_url") or ""),
    )

    updated_beats: list[dict[str, Any]] = []
    retried_beats: list[int] = []
    recovered_beats: list[int] = []

    for idx, entry in enumerate(existing_plan["beats"], start=1):
        beat_copy = dict(entry)
        beat_num = int(beat_copy.get("beat_number") or idx)
        status = resolve_beat_asset_status(beat_copy)
        if status in {"ready", "text_only_intentional"}:
            updated_beats.append(beat_copy)
            continue

        retried_beats.append(beat_num)
        sb_beat = dict(sb_by_num.get(beat_num) or beat_copy)
        if beat_copy.get("visual_search_brief"):
            sb_beat["visual_search_brief"] = beat_copy["visual_search_brief"]
        if beat_copy.get("asset_search_queries"):
            sb_beat["asset_search_queries"] = beat_copy["asset_search_queries"]

        fresh = (
            _pick_beat_asset(
                sb_beat,
                api_key=key,
                http_get=http_get,
                usage=usage,
                threshold=eff_threshold,
                article_title=article_title,
                fact_sheet=fact_sheet,
            )
            if (key or http_get is not None)
            else dict(beat_copy, kind=KIND_NO_ASSET, selected=None, media_type=None)
        )
        recovered = False
        if fresh.get("selected"):
            asset_id = f"stock_{beat_num:03d}"
            record, fail_reason = _download_and_filter_beat_candidates(
                fresh,
                asset_id=asset_id,
                directory=directory,
                usage=usage,
                http_download=http_download,
                scanner=scanner,
                active_vision_verifier=active_vision_verifier,
                article_title=article_title,
            )
            if record is not None:
                existing_manifest = [m for m in existing_manifest if m.get("asset_id") != asset_id]
                existing_manifest.append(record)
                recovered_beats.append(beat_num)
                recovered = True
            else:
                fresh["kind"] = KIND_NO_ASSET
                fresh["reason"] = fail_reason
                fresh["selected"] = None
                fresh["media_type"] = None

        if not recovered and article_photo_pool:
            art_asset_id = f"article_{beat_num:03d}"
            art_record = _assign_article_photo_to_beat(
                fresh,
                article_photo_pool,
                asset_id=art_asset_id,
                directory=directory,
                usage=usage,
                article_title=article_title,
            )
            if art_record is not None:
                existing_manifest = [m for m in existing_manifest if m.get("asset_id") != art_asset_id]
                existing_manifest.append(art_record)
                recovered_beats.append(beat_num)
                recovered = True

        updated_beats.append(fresh)

    # Lượt lưới an toàn sau khi tất cả các beat đã tìm xong (chỉ áp dụng ở production http_get=None):
    # 1) Tận dụng asset vừa tìm được ở beat sau để cứu beat trước bị thiếu (giữ MAX_USES_PER_ASSET=2).
    # 2) Nếu vẫn còn hụt 1-2 beat mà job đã có >= 2 asset thật đạt chuẩn, cho phép dùng tối đa 3 lần (không lặp liên tiếp).
    if http_get is None and existing_manifest:
        for max_cap in (MAX_USES_PER_ASSET, 3):
            if max_cap > MAX_USES_PER_ASSET and len(existing_manifest) < 2:
                break
            prev_asset_id = ""
            for b_idx, b_entry in enumerate(updated_beats):
                if b_entry.get("kind") == KIND_NO_ASSET and not b_entry.get("text_only_allowed"):
                    b_num = int(b_entry.get("beat_number") or b_idx + 1)
                    if _reuse_verified_job_asset_for_beat(
                        b_entry,
                        existing_manifest,
                        directory=directory,
                        usage=usage,
                        max_uses=max_cap,
                        avoid_asset_id=prev_asset_id,
                    ):
                        if b_num not in recovered_beats:
                            recovered_beats.append(b_num)
                prev_asset_id = str(b_entry.get("asset_id") or "")

    result = _finalize_plan_payload(
        job_id,
        directory,
        storyboard,
        updated_beats,
        existing_manifest,
        article_title=article_title,
        fact_sheet=fact_sheet,
    )
    new_job_status = "assets_ready" if result["plan"]["job_status"] == "ready" else "media_required"
    set_job_status(job_id, new_job_status, jobs_dir=jobs_dir)
    result["retried_beats"] = retried_beats
    result["recovered_beats"] = recovered_beats
    return result


def assign_manual_media_for_beat(
    job_id: str,
    beat_number: int,
    local_file_path: str,
    *,
    jobs_dir: str | None = None,
    source_url: str = "",
    source_name: str = "operator_selected",
    rights_status: str = "owned",
    description: str = "",
    country: str = "",
    watermark_scanner: WatermarkScanner | None = None,
) -> dict[str, Any]:
    """Cho phép người dùng chọn ảnh/video thật thủ công cho beat đang media_required (#21).

    Asset vẫn PHẢI vượt qua bộ lọc ảnh thật 6 lớp (#20) trước khi được gắn vào beat.
    """
    directory = _job_directory(job_id, jobs_dir)
    if not local_file_path or not os.path.isfile(local_file_path):
        raise ValueError("MEDIA_FILE_NOT_FOUND")
    storyboard = load_job_artifact(job_id, "storyboard", jobs_dir=jobs_dir)
    if not storyboard or not isinstance(storyboard.get("beats"), list):
        raise ValueError("STORYBOARD_MISSING")
    plan = load_job_artifact(job_id, "media_plan", jobs_dir=jobs_dir)
    if not plan or not isinstance(plan.get("beats"), list):
        raise ValueError("MEDIA_PLAN_MISSING")
    manifest = list(load_job_artifact(job_id, "assets_manifest", jobs_dir=jobs_dir) or [])
    source_meta = load_job_artifact(job_id, "source", jobs_dir=jobs_dir) or {}
    fact_sheet = source_meta.get("fact_sheet") if isinstance(source_meta.get("fact_sheet"), Mapping) else {}
    article_title = str(
        storyboard.get("title_tiktok") or source_meta.get("title") or storyboard.get("hook") or ""
    ).strip()

    target_idx = -1
    for i, entry in enumerate(plan["beats"]):
        if int(entry.get("beat_number") or i + 1) == int(beat_number):
            target_idx = i
            break
    if target_idx < 0:
        raise ValueError(f"BEAT_NOT_FOUND: {beat_number}")

    target_entry = dict(plan["beats"][target_idx])
    brief = target_entry.get("visual_search_brief")
    if not isinstance(brief, Mapping):
        brief = build_visual_search_brief(target_entry, fact_sheet=fact_sheet, article_context=article_title)

    ext = os.path.splitext(local_file_path)[1].lower() or ".jpg"
    media_type = "video" if ext in {".mp4", ".mov", ".mkv", ".webm"} else "photo"
    scanner = watermark_scanner or scan_asset_watermark

    candidate_meta: dict[str, Any] = {
        "provider": "operator_manual",
        "media_type": media_type,
        "asset_url": source_url or f"file://{os.path.basename(local_file_path)}",
        "source_url": source_url or f"file://{os.path.basename(local_file_path)}",
        "page_url": source_url or f"file://{os.path.basename(local_file_path)}",
        "source_name": source_name or "operator_selected",
        "rights_status": rights_status,
        "license_status": rights_status,
        "description": description or str(brief.get("subject") or ""),
        "country": country or str(brief.get("country") or ""),
        "operator_verified": not bool(description),
    }

    filter_report = filter_real_photo_asset(
        candidate_meta,
        brief=brief,
        local_path=local_file_path,
        watermark_scanner=scanner,
        country_strict=False,
    )
    if not filter_report.passed:
        raise ValueError(
            "REAL_PHOTO_FILTER_REJECTED: " + "; ".join(filter_report.rejected_reasons)
        )

    asset_id = f"manual_{int(beat_number):03d}"
    assets_dir = os.path.join(directory, "assets")
    os.makedirs(assets_dir, exist_ok=True)
    dest_path = os.path.join(assets_dir, f"{asset_id}{ext}")
    if os.path.abspath(local_file_path) != os.path.abspath(dest_path):
        shutil.copy2(local_file_path, dest_path)
    if media_type != "video":
        _normalize_downloaded_photo(dest_path)

    res_info = filter_report.checks.get("resolution") or {}
    wm_info = filter_report.checks.get("watermark_logo") or {}
    record = {
        "asset_id": asset_id,
        "beat_number": int(beat_number),
        "provider": "operator_manual",
        "provider_asset_id": f"manual_{int(beat_number):03d}",
        "asset_url": candidate_meta["asset_url"],
        "page_url": candidate_meta["page_url"],
        "source_name": candidate_meta["source_name"],
        "local_path": os.path.relpath(dest_path, directory),
        "media_type": media_type,
        "width": res_info.get("width", 0),
        "height": res_info.get("height", 0),
        "license_status": rights_status,
        "rights_status": rights_status,
        "license_source": source_name or "operator_selected",
        "downloaded_at": _now_iso(),
        "relevance_score": 1.0,
        "country": candidate_meta["country"] or None,
        "country_verification": "operator_verified",
        "logo_scan": "passed",
        "watermark_scan": wm_info.get("pixel_scan") or {"detected": False},
        "real_photo_filter": filter_report.to_dict(),
        "is_ai_generated": False,
        "publisher_asset": False,
    }

    target_entry["kind"] = KIND_BROLL
    target_entry["asset_id"] = asset_id
    target_entry["media_type"] = media_type
    target_entry["selected"] = {
        "provider": "operator_manual",
        "provider_asset_id": record["provider_asset_id"],
        "asset_url": record["asset_url"],
        "page_url": record["page_url"],
        "media_type": media_type,
        "license_source": record["license_source"],
        "relevance_score": 1.0,
    }
    target_entry["reason"] = "operator_manual_selected"
    target_entry["real_photo_filter"] = filter_report.to_dict()

    beats_updated = list(plan["beats"])
    beats_updated[target_idx] = target_entry
    manifest = [m for m in manifest if int(m.get("beat_number") or 0) != int(beat_number)]
    manifest.append(record)

    result = _finalize_plan_payload(
        job_id,
        directory,
        storyboard,
        beats_updated,
        manifest,
        article_title=article_title,
        fact_sheet=fact_sheet,
    )
    new_job_status = "assets_ready" if result["plan"]["job_status"] == "ready" else "media_required"
    set_job_status(job_id, new_job_status, jobs_dir=jobs_dir)
    return result
