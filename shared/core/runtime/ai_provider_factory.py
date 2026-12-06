#!/usr/bin/env python3
"""Port-driven AI Provider dispatcher (ChatGPT / Gemini / custom injected adapters).

Decouples ``shared.core`` completely from Playwright browser automators under
``apps/``. Composition roots or tests may register custom ``VideoScriptGeneratorPort``
and ``ArticleScriptGeneratorPort`` implementations via ``register_video_provider``
and ``register_article_provider``; if unregistered at first call, default adapters
are bootstrapped dynamically via ``importlib``.
"""

from __future__ import annotations

import importlib
import json
import os
from typing import Any

from shared.infra.paths import AI_PROVIDER_CONFIG_JSON, PROJECT_ROOT as _PROJECT_ROOT
from shared.ports.ai_provider import ArticleScriptGeneratorPort, VideoScriptGeneratorPort

PROJECT_ROOT = str(_PROJECT_ROOT)
CONFIG_FILE = str(AI_PROVIDER_CONFIG_JSON)

_VIDEO_PROVIDERS: dict[str, VideoScriptGeneratorPort] = {}
_ARTICLE_PROVIDERS: dict[str, ArticleScriptGeneratorPort] = {}
_DEFAULT_ADAPTER_MODULE = "shared.adapters.ai"


def register_video_provider(
    name: str,
    provider: VideoScriptGeneratorPort,
    *,
    overwrite: bool = True,
) -> None:
    key = str(name or "").strip().lower()
    if not key:
        return
    if overwrite or key not in _VIDEO_PROVIDERS:
        _VIDEO_PROVIDERS[key] = provider


def register_article_provider(
    name: str,
    provider: ArticleScriptGeneratorPort,
    *,
    overwrite: bool = True,
) -> None:
    key = str(name or "").strip().lower()
    if not key:
        return
    if overwrite or key not in _ARTICLE_PROVIDERS:
        _ARTICLE_PROVIDERS[key] = provider


def _ensure_providers_bootstrapped() -> None:
    if _VIDEO_PROVIDERS and _ARTICLE_PROVIDERS:
        return
    try:
        mod = importlib.import_module(_DEFAULT_ADAPTER_MODULE)
        bootstrap = getattr(mod, "ensure_default_providers_registered", None)
        if callable(bootstrap):
            bootstrap()
    except Exception as err:
        print(f"⚠️ AI Factory: không thể nạp adapter mặc định ({err})")


def get_configured_ai_provider() -> str:
    """Đọc AI Provider từ môi trường hoặc file cấu hình hệ thống (mặc định 'chatgpt')."""
    provider = os.environ.get("AI_PROVIDER", "").strip().lower()
    if not provider:
        if os.path.exists(CONFIG_FILE):
            try:
                with open(CONFIG_FILE, "r", encoding="utf-8") as f:
                    data = json.load(f)
                    provider = str(data.get("provider", "chatgpt")).strip().lower()
            except Exception:
                provider = "chatgpt"
        else:
            provider = "chatgpt"

    if provider in {"gemini", "google_gemini", "gemini_web"}:
        return "gemini"
    return "chatgpt"


def save_configured_ai_provider(provider: str) -> str:
    """Lưu AI Provider vào file cấu hình trên đĩa và cập nhật biến môi trường."""
    clean_provider = (
        "gemini"
        if str(provider).strip().lower() in {"gemini", "google_gemini", "gemini_web"}
        else "chatgpt"
    )
    os.environ["AI_PROVIDER"] = clean_provider
    os.makedirs(os.path.dirname(CONFIG_FILE), exist_ok=True)
    try:
        with open(CONFIG_FILE, "w", encoding="utf-8") as f:
            json.dump({"provider": clean_provider}, f, indent=4)
    except Exception as e:
        print(f"⚠️ Lỗi lưu cấu hình AI Provider: {e}")
    return clean_provider


def _should_allow_gemini_fallback() -> bool:
    """Chỉ cho phép fallback sang Gemini nếu cấu hình cho phép rõ ràng."""
    if os.path.exists(CONFIG_FILE):
        try:
            with open(CONFIG_FILE, "r", encoding="utf-8") as f:
                data = json.load(f)
                return bool(data.get("allow_gemini_fallback", False))
        except Exception:
            pass
    return False


def analyze_video_content(
    video_path: str,
    caption: str,
    provider: str | None = None,
    is_tele_bot: bool = False,
    extra_content: str = "",
    profile_id: str | None = None,
    channel_id: str | None = None,
    repair_instruction: str = "",
    source_type: str = "tiktok",
    experiment_content_key: str = "",
    edit_mode: str = "",
    whisper_transcript: str = "",
    hide_chrome: bool = False,
    enable_auto_fallback: bool = True,
) -> dict[str, Any] | None:
    """Sinh kịch bản video qua AI Provider port được cấu hình hoặc đăng ký."""
    _ensure_providers_bootstrapped()
    selected_provider = (provider or get_configured_ai_provider()).lower()
    print(f"   🤖 AI Factory: Đã kích hoạt nhà cung cấp '[{selected_provider.upper()}]'")

    result: dict[str, Any] | None = None
    primary = _VIDEO_PROVIDERS.get(selected_provider) or _VIDEO_PROVIDERS.get("chatgpt")
    if primary is not None:
        result = primary.analyze_video(
            video_path=video_path,
            caption=caption,
            is_tele_bot=is_tele_bot,
            extra_content=extra_content,
            profile_id=profile_id,
            repair_instruction=repair_instruction,
            source_type=source_type,
            experiment_content_key=experiment_content_key,
            edit_mode=edit_mode,
            whisper_transcript=whisper_transcript,
            hide_chrome=hide_chrome,
        )

    if selected_provider == "gemini":
        if not result:
            print(
                "   ⚠️ Gemini không trả về kịch bản hợp lệ. "
                "Giữ nguyên lựa chọn Gemini (không mở ChatGPT)..."
            )
    else:
        if not result and enable_auto_fallback and _should_allow_gemini_fallback():
            gemini = _VIDEO_PROVIDERS.get("gemini")
            if gemini is not None:
                print(
                    "   ⚠️ ChatGPT gặp lỗi hoặc bận, tự động chuyển sang Gemini "
                    "(Web/API) dự phòng..."
                )
                result = gemini.analyze_video(
                    video_path=video_path,
                    caption=caption,
                    extra_content=extra_content,
                    profile_id=profile_id,
                    repair_instruction=repair_instruction,
                    source_type=source_type,
                    experiment_content_key=experiment_content_key,
                    edit_mode=edit_mode,
                    whisper_transcript=whisper_transcript,
                    hide_chrome=hide_chrome,
                )

    if result and isinstance(result, dict) and not str(repair_instruction or "").strip():
        try:
            from shared.core.editorial_writer import polish_editorial_content

            target_ch = (
                str(channel_id or profile_id or "Adsupnews").replace("@", "").strip()
                or "Adsupnews"
            )
            polished, meta = polish_editorial_content(
                result,
                channel_id=target_ch,
                source_type=source_type,
                caption=caption,
                whisper_transcript=whisper_transcript,
                edit_mode=edit_mode,
            )
            if meta.get("applied"):
                print(
                    f"   ✍️ [Bước 2 — BTV ({meta.get('model')}) | {target_ch}] "
                    f"Đã nâng cấp kịch bản! Hook mới: {str(polished.get('hook') or '')[:85]}"
                )
                result = polished
            elif meta.get("reason") not in {"disabled", "skipped_by_stage1"}:
                print(f"   ℹ️ [Bước 2 — BTV] Giữ bản Bước 1 ({meta.get('reason')})")
        except Exception as stage2_err:
            print(f"   ⚠️ [Bước 2 — BTV] Lỗi nhẹ ({stage2_err}) → giữ bản Bước 1 an toàn")

    return result


def analyze_article_content(
    article_title: str,
    article_content: str,
    article_url: str = "",
    id_tiktok: str = "",
    repair_instruction: str = "",
    provider: str | None = None,
    enable_auto_fallback: bool = True,
    extra_content: str = "",
    hide_chrome: bool = False,
    article_data: dict[str, Any] | None = None,
) -> dict[str, Any] | None:
    """Sinh kịch bản cho bài viết báo chí qua AI Provider port."""
    _ensure_providers_bootstrapped()
    selected_provider = (provider or get_configured_ai_provider()).lower()
    print(f"   🤖 AI Factory (Article): Đã kích hoạt nhà cung cấp '[{selected_provider.upper()}]'")

    result: dict[str, Any] | None = None
    primary = _ARTICLE_PROVIDERS.get(selected_provider) or _ARTICLE_PROVIDERS.get("chatgpt")
    if primary is not None:
        result = primary.analyze_article(
            article_title=article_title,
            article_content=article_content,
            article_url=article_url,
            id_tiktok=id_tiktok,
            repair_instruction=repair_instruction,
            extra_content=extra_content,
            hide_chrome=hide_chrome,
            article_data=article_data,
        )

    if selected_provider == "gemini":
        if not result:
            print(
                "   ⚠️ Gemini không trả về kịch bản cho bài viết. "
                "Giữ nguyên lựa chọn Gemini (không mở ChatGPT)..."
            )
    else:
        if not result and enable_auto_fallback and _should_allow_gemini_fallback():
            gemini = _ARTICLE_PROVIDERS.get("gemini")
            if gemini is not None:
                print(
                    "   ⚠️ ChatGPT gặp lỗi, tự động chuyển sang Gemini làm dự phòng "
                    "cho bài viết..."
                )
                result = gemini.analyze_article(
                    article_title=article_title,
                    article_content=article_content,
                    article_url=article_url,
                    id_tiktok=id_tiktok,
                    repair_instruction=repair_instruction,
                    extra_content=extra_content,
                    hide_chrome=hide_chrome,
                    article_data=article_data,
                )

    if result and isinstance(result, dict) and not str(repair_instruction or "").strip():
        try:
            from shared.core.editorial_writer import polish_editorial_content

            target_ch = str(id_tiktok or "Adsupnews").replace("@", "").strip() or "Adsupnews"
            polished, meta = polish_editorial_content(
                result,
                channel_id=target_ch,
                source_type="article",
                caption=article_title,
                article_content=article_content,
            )
            if meta.get("applied"):
                print(
                    f"   ✍️ [Bước 2 — BTV Bài Báo ({meta.get('model')}) | {target_ch}] "
                    f"Đã nâng cấp kịch bản! Hook mới: {str(polished.get('hook') or '')[:85]}"
                )
                result = polished
            elif meta.get("reason") not in {"disabled", "skipped_by_stage1"}:
                print(f"   ℹ️ [Bước 2 — BTV Bài Báo] Giữ bản Bước 1 ({meta.get('reason')})")
        except Exception as stage2_err:
            print(f"   ⚠️ [Bước 2 — BTV Bài Báo] Lỗi nhẹ ({stage2_err}) → giữ bản Bước 1 an toàn")

    return result
