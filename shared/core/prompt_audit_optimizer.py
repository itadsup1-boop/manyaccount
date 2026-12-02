"""ChatGPT Prompt Compliance Audit & JSON-Safe Editorial Prompt Optimizer.

Strict safety guarantee:
- Optimizes ONLY the per-channel editorial directive (Hook, structure, tone, banned patterns).
- NEVER modifies JSON output schema, field names, evidence contracts, or cross-channel data.
"""

from __future__ import annotations

import json
import os
import re
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

VN_TZ = timezone(timedelta(hours=7))

FORBIDDEN_JSON_MUTATION_PATTERNS: list[tuple[str, str]] = [
    (r"(?i)\bmarkdown\b", "Không được yêu cầu trả về định dạng Markdown"),
    (r"```", "Không được chứa code fence ``` trong chỉ đạo nội dung"),
    (r"(?i)(đổi tên|bỏ|xóa|thêm)\s+(field|trường|key)\s*json", "Cấm thay đổi tên hoặc cấu trúc field JSON"),
    (r"(?i)không\s+(cần\s+)?trả(\s+về)?\s+json", "Cấm tắt chế độ trả về JSON"),
    (r"(?i)output_schema|claim_register|should_make_video|topic_fit", "Cấm can thiệp vào các trường hệ thống khóa cứng"),
]

MAX_DIRECTIVE_CHARS = 1500


def _vn_now_iso() -> str:
    return datetime.now(VN_TZ).isoformat(timespec="seconds")


def validate_safe_directive(text: str) -> tuple[bool, list[str]]:
    """Validate that an editorial directive cannot corrupt JSON output or bloat prompts."""
    cleaned = str(text or "").strip()
    errors: list[str] = []
    if not cleaned:
        errors.append("Nội dung chỉ đạo không được để trống.")
        return False, errors
    if len(cleaned) > MAX_DIRECTIVE_CHARS:
        errors.append(f"Chỉ đạo quá dài ({len(cleaned)}/{MAX_DIRECTIVE_CHARS} ký tự) — dễ làm trôi lệnh ChatGPT.")
    for pattern, reason in FORBIDDEN_JSON_MUTATION_PATTERNS:
        if re.search(pattern, cleaned):
            errors.append(reason)
    return len(errors) == 0, errors


def _extract_hook_and_title(parsed: Any) -> tuple[str, str, str]:
    if not isinstance(parsed, dict):
        return "", "", ""
    title = str(
        parsed.get("title_tiktok")
        or parsed.get("title")
        or parsed.get("video_title")
        or parsed.get("caption")
        or parsed.get("headline")
        or ""
    ).strip()
    hook = str(
        parsed.get("hook")
        or parsed.get("selected_hook")
        or parsed.get("hook_text")
        or parsed.get("opening_hook")
        or title
        or ""
    ).strip()
    script = str(
        parsed.get("script_voice")
        or parsed.get("script")
        or parsed.get("voice_script")
        or parsed.get("narration")
        or parsed.get("content")
        or ""
    ).strip()
    return title, hook, script


def _check_json_schema(parsed: Any, status: str) -> tuple[bool, list[str]]:
    if status.strip().lower() != "success" or not isinstance(parsed, dict) or not parsed:
        return False, ["Không parse được JSON hoặc gọi ChatGPT lỗi"]
    missing: list[str] = []
    # Support both full script schema (title_tiktok/hook/script_voice/beats) and hook/title mode schemas
    has_any_content = any(
        bool(parsed.get(k))
        for k in (
            "script_voice",
            "script",
            "voice_script",
            "narration",
            "hook",
            "selected_hook",
            "hook_text",
            "title_tiktok",
            "title",
            "scenes",
            "beats",
            "should_make_video",
        )
    )
    if not has_any_content:
        missing.append("Thiếu toàn bộ trường nội dung chính (title_tiktok/hook/script_voice/beats)")
    if "should_make_video" in parsed and parsed.get("should_make_video") is True:
        if not (parsed.get("title_tiktok") or parsed.get("title") or parsed.get("hook") or parsed.get("selected_hook") or parsed.get("hook_text")):
            missing.append("Thiếu title_tiktok/hook")
        if not (parsed.get("script_voice") or parsed.get("script") or parsed.get("voice_script") or parsed.get("scenes") or parsed.get("beats")):
            missing.append("Thiếu script_voice/beats")
    return len(missing) == 0, missing


def audit_chatgpt_logs(
    project_root: str,
    channel_id: str | None = None,
    limit: int = 30,
) -> dict[str, Any]:
    """Inspect recent ChatGPT logs to verify Playbook injection, JSON schema validity, and compliance."""
    logs_dir = Path(project_root) / "data" / "chatgpt_logs"
    if not logs_dir.exists():
        return {
            "summary": {
                "total_checked": 0,
                "json_valid_count": 0,
                "json_valid_rate": 0.0,
                "playbook_injected_count": 0,
                "playbook_injected_rate": 0.0,
                "directive_injected_count": 0,
                "avg_compliance_score": 0.0,
                "avg_prompt_length": 0,
            },
            "items": [],
        }

    # Gather json files sorted by mtime desc (fast: stat only, read only top N)
    candidates: list[tuple[float, Path]] = []
    target_ch = (channel_id or "").strip().lower()
    with os.scandir(logs_dir) as it:
        for entry in it:
            if not entry.is_file():
                continue
            name = entry.name
            if not (name.startswith("chatgpt_") and name.endswith(".json")):
                continue
            if target_ch and target_ch not in name.lower():
                continue
            try:
                candidates.append((entry.stat().st_mtime, Path(entry.path)))
            except OSError:
                continue

    candidates.sort(key=lambda x: x[0], reverse=True)
    selected = candidates[: max(1, min(limit, 80))]

    items: list[dict[str, Any]] = []
    json_ok_cnt = 0
    pb_cnt = 0
    dir_cnt = 0
    total_score = 0
    total_prompt_len = 0

    for _, path in selected:
        try:
            with open(path, "r", encoding="utf-8") as f:
                raw = json.load(f)
        except Exception:
            continue

        prompt = str(raw.get("prompt") or "")
        status = str(raw.get("status") or "unknown")
        parsed = raw.get("parsed_result")
        err_msg = str(raw.get("error_message") or "")
        ch = str(raw.get("id_tiktok") or "unknown")
        src_type = str(raw.get("source_type") or "unknown")
        ts = str(raw.get("timestamp") or "")
        src_url = str(raw.get("source_url") or "")

        playbook_injected = ("BÀI HỌC HIỆU SUẤT" in prompt) or ("PLAYBOOK" in prompt)
        directive_injected = "CHỈ ĐẠO NỘI DUNG TỐI ƯU" in prompt
        json_valid, missing_keys = _check_json_schema(parsed, status)
        title, hook, script = _extract_hook_and_title(parsed)
        hook_words = len(hook.split()) if hook else 0

        # Compliance scoring (0-100)
        score = 0
        notes: list[str] = []
        if json_valid:
            score += 45
            notes.append("JSON hợp lệ đúng schema")
        else:
            notes.append("Lỗi JSON: " + "; ".join(missing_keys or [err_msg or status]))

        if playbook_injected:
            score += 25
            notes.append("Đã bơm Playbook tự học vào Prompt")
        else:
            notes.append("Chưa có Playbook trong Prompt (chạy trước khi duyệt Playbook hoặc chưa bật)")

        if hook_words > 0:
            if hook_words <= 18:
                score += 20
                notes.append(f"Hook gọn ({hook_words} từ ≤ 18)")
            else:
                score += 8
                notes.append(f"Hook hơi dài ({hook_words} từ > 18)")
        elif json_valid:
            notes.append("Không tìm thấy trường Hook")

        if directive_injected:
            score += 10
            notes.append("Đã áp dụng Chỉ đạo Prompt tối ưu")
        elif json_valid and not err_msg:
            score += 10

        if json_valid:
            json_ok_cnt += 1
        if playbook_injected:
            pb_cnt += 1
        if directive_injected:
            dir_cnt += 1
        total_score += score
        total_prompt_len += len(prompt)

        items.append(
            {
                "filename": path.name,
                "timestamp": ts,
                "channel_id": ch,
                "source_type": src_type,
                "source_url": src_url,
                "status": status,
                "error_message": err_msg,
                "prompt_length": len(prompt),
                "playbook_injected": playbook_injected,
                "directive_injected": directive_injected,
                "json_valid": json_valid,
                "missing_keys": missing_keys,
                "hook_word_count": hook_words,
                "compliance_score": score,
                "compliance_notes": notes,
                "title_preview": title[:160],
                "hook_preview": hook[:180],
                "script_preview": script[:260],
            }
        )

    n = len(items)
    return {
        "summary": {
            "total_checked": n,
            "json_valid_count": json_ok_cnt,
            "json_valid_rate": round((json_ok_cnt / n) * 100, 1) if n else 0.0,
            "playbook_injected_count": pb_cnt,
            "playbook_injected_rate": round((pb_cnt / n) * 100, 1) if n else 0.0,
            "directive_injected_count": dir_cnt,
            "avg_compliance_score": round(total_score / n, 1) if n else 0.0,
            "avg_prompt_length": round(total_prompt_len / n) if n else 0,
        },
        "items": items,
    }


def get_chatgpt_log_detail(project_root: str, filename: str) -> dict[str, Any] | None:
    """Safely read a single ChatGPT log file by basename."""
    safe_name = os.path.basename(filename)
    if not (safe_name.startswith("chatgpt_") and safe_name.endswith(".json")):
        return None
    path = Path(project_root) / "data" / "chatgpt_logs" / safe_name
    if not path.exists() or not path.is_file():
        return None
    with open(path, "r", encoding="utf-8") as f:
        data = json.load(f)
    return {
        "filename": safe_name,
        "timestamp": data.get("timestamp", ""),
        "channel_id": data.get("id_tiktok", ""),
        "source_type": data.get("source_type", ""),
        "source_url": data.get("source_url", ""),
        "status": data.get("status", ""),
        "error_message": data.get("error_message", ""),
        "prompt": str(data.get("prompt") or ""),
        "parsed_result": data.get("parsed_result"),
        "raw_response": str(data.get("raw_response") or "")[:8000],
    }


class PromptDirectiveStore:
    """Versioned, per-channel editorial directive store (JSON-schema-locked)."""

    def __init__(self, path: str | Path | None = None):
        if path is None:
            root = Path(__file__).resolve().parents[2]
            path = root / "data" / "ai_prompt_directives.json"
        self.path = Path(path)

    def _load(self) -> dict[str, Any]:
        if not self.path.exists():
            return {}
        try:
            with open(self.path, "r", encoding="utf-8") as f:
                data = json.load(f)
                return data if isinstance(data, dict) else {}
        except Exception:
            return {}

    def _save(self, data: dict[str, Any]) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
        os.replace(tmp, self.path)

    def get_channel(self, channel_id: str) -> dict[str, Any]:
        data = self._load()
        entry = data.get(channel_id)
        if not isinstance(entry, dict):
            return {
                "channel_id": channel_id,
                "active_version": 0,
                "active_directive": "",
                "active_updated_at": "",
                "pending_directive": "",
                "pending_rationale": "",
                "pending_created_at": "",
                "pending_model": "",
                "history": [],
            }
        return entry

    def get_active_directive(self, channel_id: str) -> str:
        entry = self.get_channel(channel_id)
        return str(entry.get("active_directive") or "").strip()

    def save_proposal(
        self,
        channel_id: str,
        proposed_directive: str,
        rationale: str,
        model_used: str = "",
    ) -> dict[str, Any]:
        ok, errs = validate_safe_directive(proposed_directive)
        if not ok:
            raise ValueError("Đề xuất vi phạm quy tắc khóa JSON: " + "; ".join(errs))
        data = self._load()
        entry = self.get_channel(channel_id)
        entry["pending_directive"] = proposed_directive.strip()
        entry["pending_rationale"] = rationale.strip()
        entry["pending_created_at"] = _vn_now_iso()
        entry["pending_model"] = model_used
        data[channel_id] = entry
        self._save(data)
        return entry

    def approve_proposal(self, channel_id: str) -> dict[str, Any]:
        data = self._load()
        entry = self.get_channel(channel_id)
        pending = str(entry.get("pending_directive") or "").strip()
        if not pending:
            raise ValueError("Không có đề xuất tối ưu nào đang chờ duyệt cho kênh này.")
        ok, errs = validate_safe_directive(pending)
        if not ok:
            raise ValueError("Không thể duyệt vì vi phạm quy tắc khóa JSON: " + "; ".join(errs))

        # Push current active to history
        if entry.get("active_directive"):
            history = list(entry.get("history") or [])
            history.insert(
                0,
                {
                    "version": entry.get("active_version", 1),
                    "directive": entry.get("active_directive", ""),
                    "updated_at": entry.get("active_updated_at", ""),
                },
            )
            entry["history"] = history[:10]

        entry["active_version"] = int(entry.get("active_version") or 0) + 1
        entry["active_directive"] = pending
        entry["active_updated_at"] = _vn_now_iso()
        entry["pending_directive"] = ""
        entry["pending_rationale"] = ""
        entry["pending_created_at"] = ""
        entry["pending_model"] = ""
        data[channel_id] = entry
        self._save(data)
        return entry

    def reject_proposal(self, channel_id: str) -> dict[str, Any]:
        data = self._load()
        entry = self.get_channel(channel_id)
        entry["pending_directive"] = ""
        entry["pending_rationale"] = ""
        entry["pending_created_at"] = ""
        entry["pending_model"] = ""
        data[channel_id] = entry
        self._save(data)
        return entry

    def rollback(self, channel_id: str) -> dict[str, Any]:
        data = self._load()
        entry = self.get_channel(channel_id)
        history = list(entry.get("history") or [])
        if not history:
            # Clear active back to default
            entry["active_version"] = 0
            entry["active_directive"] = ""
            entry["active_updated_at"] = _vn_now_iso()
        else:
            prev = history.pop(0)
            entry["active_version"] = prev.get("version", max(0, int(entry.get("active_version") or 1) - 1))
            entry["active_directive"] = prev.get("directive", "")
            entry["active_updated_at"] = _vn_now_iso()
            entry["history"] = history
        data[channel_id] = entry
        self._save(data)
        return entry


def load_active_prompt_directive(channel_id: str) -> str:
    """Safe helper called by prompt_builder.py to inject the approved editorial directive."""
    if not channel_id:
        return ""
    try:
        directive = PromptDirectiveStore().get_active_directive(channel_id)
        if not directive:
            return ""
        ok, _ = validate_safe_directive(directive)
        return directive if ok else ""
    except Exception:
        return ""


def propose_prompt_optimization(project_root: str, channel_id: str) -> dict[str, Any]:
    """Use Gemini (text-only) to propose a concise, JSON-safe editorial prompt upgrade for one channel."""
    from shared.core.self_learning_critic import SelfLearningStore, call_gemini_text_json

    store = PromptDirectiveStore()
    current = store.get_channel(channel_id)
    learning_state = SelfLearningStore().get_channel(channel_id)
    active_pb = learning_state.get("active_playbook") or {}
    audit = audit_chatgpt_logs(project_root, channel_id=channel_id, limit=12)

    recent_samples = [
        {
            "source_type": item["source_type"],
            "json_valid": item["json_valid"],
            "hook_words": item["hook_word_count"],
            "hook": item["hook_preview"],
            "notes": item["compliance_notes"],
        }
        for item in audit.get("items", [])[:6]
    ]

    prompt = (
        f"Bạn là chuyên gia tối ưu Prompt biên tập video ngắn cho riêng kênh `{channel_id}`.\n"
        "NHIỆM VỤ: Dựa trên Playbook hiệu suất và các mẫu kịch bản ChatGPT vừa viết cho kênh này, "
        "hãy viết một khối CHỈ ĐẠO NỘI DUNG TỐI ƯU ngắn gọn (tối đa 900 ký tự, tiếng Việt) để giúp ChatGPT "
        "viết Hook bén hơn, đúng nhịp kênh và tránh các lỗi thường gặp.\n\n"
        "QUY TẮC KHÓA CỨNG (BẮT BUỘC TUÂN THỦ):\n"
        "1. CHỈ viết về văn phong, cách mở Hook, cấu trúc kể chuyện, từ ngữ nên dùng / nên tránh.\n"
        "2. TUYỆT ĐỐI KHÔNG nhắc tới cấu trúc JSON, tên field, Markdown, schema, hay yêu cầu đổi/bỏ trường.\n"
        "3. CHỈ dùng dữ liệu của kênh này, không trộn với kênh khác.\n\n"
        f"PLAYBOOK HIỆN TẠI CỦA KÊNH `{channel_id}`:\n"
        f"{json.dumps(active_pb, ensure_ascii=False)}\n\n"
        f"CHỈ ĐẠO TỐI ƯU ĐANG CHẠY:\n{current.get('active_directive') or '(Chưa có — đang dùng prompt mặc định)'}\n\n"
        f"MẪU CHATGPT VỪA CHẠY GẦN ĐÂY:\n{json.dumps(recent_samples, ensure_ascii=False)}\n\n"
        'Chỉ trả về JSON thuần gồm đúng 2 key: {"directive": "văn bản gạch đầu dòng tối đa 900 ký tự", "rationale": "giải thích ngắn gọn lý do cải thiện 2-3 câu"}'
    )

    result, model_used = call_gemini_text_json(prompt)
    directive = str(result.get("directive") or "").strip()
    rationale = str(result.get("rationale") or "").strip()
    if not directive:
        raise RuntimeError("Gemini không trả về nội dung chỉ đạo hợp lệ.")

    updated = store.save_proposal(
        channel_id=channel_id,
        proposed_directive=directive,
        rationale=rationale or "Tối ưu văn phong Hook và nhịp kịch bản dựa trên Playbook & log thực tế.",
        model_used=model_used,
    )
    return updated
