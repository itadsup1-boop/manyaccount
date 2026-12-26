"""Command DTOs for the Publish-Video workflow."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass(frozen=True)
class PublishRenderedVideoCommand:
    local_video_path: str
    ai_result: dict[str, Any]
    source_url: str
    channel_id: str
    job_id: str = ""
    sheet_url: str = ""
    drive_folder_id: str | None = None
    source_name: str = ""
    jobs_dir: str | None = None
    qa_decision: str = ""
    qa_result: dict[str, Any] | None = None
    content_id: str = ""
    metadata: dict[str, Any] = field(default_factory=dict)
