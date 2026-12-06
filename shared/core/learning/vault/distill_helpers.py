"""Offline heuristic knowledge distillation helper."""

from __future__ import annotations

import hashlib
import json
import math
import os
import re
import sqlite3
import threading
import unicodedata
import urllib.parse
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Callable, Mapping

from shared.core.learning.vault.embeddings import _tokenize_vi

def _heuristic_distill_lines(raw_text: str, *, is_competitor: bool = False) -> list[dict[str, Any]]:
    """Deterministic offline splitter when Gemini API is unavailable."""
    chunks = [
        re.sub(r"^[\-\*\•\d\.\)\s]+", "", line).strip()
        for line in re.split(r"[\r\n]+", raw_text)
        if len(line.strip()) >= 18
    ]
    if not chunks:
        chunks = [re.sub(r"\s+", " ", raw_text).strip()[:280]]

    entries: list[dict[str, Any]] = []
    for chunk in chunks[:6]:
        lower = chunk.lower()
        if any(
            w in lower
            for w in ("tránh", "đừng", "cấm", "flop", "không nên", "tránh lỗi", "lỗi cần né", "sai lầm")
        ):
            kind = "anti_pattern"
        elif any(w in lower for w in ("hook", "mở đầu", "3 giây", "giật tít", "câu đầu")):
            kind = "hook_pattern"
        elif is_competitor:
            kind = "competitor_insight"
        else:
            kind = "domain_knowledge"
        tags = _tokenize_vi(chunk)[:5]
        entries.append(
            {
                "kind": kind,
                "title": chunk[:72],
                "content": chunk[:320],
                "example_text": "",
                "tags": tags,
            }
        )
    return entries
