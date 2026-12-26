"""Thread-safe JSONL events shared by all video creation pipelines."""

from __future__ import annotations

import json
import os
import threading
from datetime import datetime
from typing import Any, Mapping

from shared.database.jsonl_store import append_jsonl_rotating


PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
DEFAULT_QUALITY_LOG_PATH = os.path.join(PROJECT_ROOT, "data", "quality_log.jsonl")
DEFAULT_PIPELINE_EVENT_LOG_PATH = os.path.join(PROJECT_ROOT, "data", "pipeline_events.jsonl")
_QUALITY_LOG_LOCK = threading.Lock()


def append_pipeline_event(
    pipeline: str,
    item_id: str,
    stage: str,
    event: str,
    *,
    channel_id: str = "",
    message: str = "",
    error_code: str = "",
    retryable: bool | None = None,
    metadata: Mapping[str, Any] | None = None,
    log_path: str = DEFAULT_PIPELINE_EVENT_LOG_PATH,
) -> dict[str, Any]:
    """Write a step-level trace without changing the quality score contract."""
    entry: dict[str, Any] = {
        "ts": datetime.now().astimezone().isoformat(timespec="seconds"),
        "pipeline": str(pipeline or "unknown"),
        "item_id": str(item_id or ""),
        "stage": str(stage or "unknown"),
        "event": str(event or "step"),
    }
    if channel_id:
        entry["channel_id"] = str(channel_id)
    if message:
        entry["message"] = str(message)
    if error_code:
        entry["error_code"] = str(error_code)
    if retryable is not None:
        entry["retryable"] = bool(retryable)
    if metadata:
        entry["metadata"] = dict(metadata)

    with _QUALITY_LOG_LOCK:
        append_jsonl_rotating(log_path, entry)
    return entry


def append_quality_event(
    pipeline: str,
    source_name: str,
    quality_score: int,
    status: str,
    reason: str = "",
    *,
    stage: str = "",
    item_id: str = "",
    error_code: str = "",
    retryable: bool | None = None,
    message: str = "",
    qa: Mapping[str, Any] | None = None,
    evidence_path: str = "",
    source_url: str = "",
    content_hash: str = "",
    editorial_score: int | None = None,
    ai_quality_score: int | None = None,
    quality_breakdown: Mapping[str, Any] | None = None,
    content_id: str = "",
    production_job_id: str = "",
    channel_id: str = "",
    source_type: str = "",
    log_path: str = DEFAULT_QUALITY_LOG_PATH,
) -> dict[str, Any]:
    """Append one backward-compatible, structured pipeline event.

    ``quality_score`` remains the legacy 0-10 field consumed by existing
    reports. New deterministic article-gate telemetry is stored separately in
    ``editorial_score`` and ``quality_breakdown``; ``ai_quality_score`` is
    retained for comparison only.
    """
    normalized_status = str(status or stage or "unknown")
    entry: dict[str, Any] = {
        "ts": datetime.now().astimezone().isoformat(timespec="seconds"),
        "pl": str(pipeline or "unknown"),
        "src": str(source_name or ""),
        "score": int(quality_score or 0),
        "st": normalized_status,
        "reason": str(reason or message or ""),
        "status": normalized_status,
        "stage": str(stage or normalized_status),
    }
    if item_id:
        entry["item_id"] = str(item_id)
    if error_code:
        entry["error_code"] = str(error_code)
    if retryable is not None:
        entry["retryable"] = bool(retryable)
    if message:
        entry["message"] = str(message)
    if qa is not None:
        entry["qa"] = dict(qa)
    if evidence_path:
        entry["evidence_path"] = str(evidence_path)
    if source_url:
        entry["source_url"] = str(source_url)
    if content_hash:
        entry["content_hash"] = str(content_hash)
    if editorial_score is not None:
        entry["editorial_score"] = int(editorial_score)
    if ai_quality_score is not None:
        entry["ai_quality_score"] = int(ai_quality_score)
    if quality_breakdown is not None:
        entry["quality_breakdown"] = dict(quality_breakdown)
    if content_id:
        entry["content_id"] = str(content_id)
    if production_job_id:
        entry["production_job_id"] = str(production_job_id)
    if channel_id:
        entry["channel_id"] = str(channel_id)
    if source_type:
        entry["source_type"] = str(source_type)

    with _QUALITY_LOG_LOCK:
        append_jsonl_rotating(log_path, entry)
    return entry


def reconcile_production_and_quality_logs(
    *,
    ledger_path: str,
    quality_log_path: str = DEFAULT_QUALITY_LOG_PATH,
) -> dict[str, Any]:
    """Reconcile production_ledger vs quality_log uploaded events (A01)."""
    ledger_rows: list[dict[str, Any]] = []
    if ledger_path and os.path.isfile(ledger_path):
        with open(ledger_path, "r", encoding="utf-8", errors="replace") as fh:
            for line in fh:
                if line.strip():
                    try:
                        obj = json.loads(line)
                        if isinstance(obj, dict):
                            ledger_rows.append(obj)
                    except json.JSONDecodeError:
                        continue

    quality_uploaded: list[dict[str, Any]] = []
    quality_failed_after_upload: set[str] = set()
    if quality_log_path and os.path.isfile(quality_log_path):
        uploaded_ids: set[str] = set()
        with open(quality_log_path, "r", encoding="utf-8", errors="replace") as fh:
            for line in fh:
                if line.strip():
                    try:
                        obj = json.loads(line)
                    except json.JSONDecodeError:
                        continue
                    if not isinstance(obj, dict):
                        continue
                    st = str(obj.get("status") or obj.get("st") or "").strip().lower()
                    iid = str(obj.get("content_id") or obj.get("item_id") or obj.get("source_url") or "").strip()
                    if st in {"uploaded", "drive_uploaded", "published"}:
                        quality_uploaded.append(obj)
                        if iid:
                            uploaded_ids.add(iid)
                    elif st == "failed" and iid and iid in uploaded_ids:
                        quality_failed_after_upload.add(iid)

    ledger_keys = {
        str(r.get("content_id") or r.get("source_url") or "").strip()
        for r in ledger_rows
        if str(r.get("content_id") or r.get("source_url") or "").strip()
    }
    ledger_urls = {str(r.get("source_url") or "").strip() for r in ledger_rows if r.get("source_url")}
    seen_q_ids: dict[str, int] = {}
    duplicate_uploaded_ids: list[str] = []
    orphan_uploaded_ids: list[str] = []
    qa_failed_but_uploaded = 0
    for row in quality_uploaded:
        qa_obj = row.get("qa")
        if isinstance(qa_obj, dict) and qa_obj.get("passed") is False:
            qa_failed_but_uploaded += 1
        iid = str(row.get("content_id") or row.get("item_id") or row.get("source_url") or "").strip()
        if not iid:
            continue
        seen_q_ids[iid] = seen_q_ids.get(iid, 0) + 1
        if seen_q_ids[iid] == 2:
            duplicate_uploaded_ids.append(iid)
        if iid not in ledger_keys and iid not in ledger_urls:
            orphan_uploaded_ids.append(iid)

    return {
        "ledger_total_rows": len(ledger_rows),
        "ledger_unique_sources": len(ledger_urls),
        "quality_uploaded_rows": len(quality_uploaded),
        "quality_unique_uploaded": len(seen_q_ids),
        "row_delta": len(quality_uploaded) - len(ledger_rows),
        "duplicate_uploaded_retries": len(duplicate_uploaded_ids),
        "failed_after_drive_upload": len(quality_failed_after_upload),
        "orphan_uploaded_without_ledger": len(set(orphan_uploaded_ids)),
        "qa_failed_but_uploaded": qa_failed_but_uploaded,
    }
