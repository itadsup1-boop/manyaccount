"""Apply a conditional source credit to the final vertical video.

The credit is intentionally added as the last visual post-process so every
render mode (including pass-through/original-audio modes) follows the same
rule.  A blank ``source_name`` is a strict no-op.
"""

from __future__ import annotations

import os
import re
import subprocess
import tempfile
import uuid

from shared.core.video.ffmpeg_utils import ffmpeg_command
from shared.core.video.video_encoding import CLEAN_METADATA_ARGS, FINAL_VIDEO_ARGS


PROJECT_ROOT = os.path.dirname(
    os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
)
DEFAULT_FONT_PATH = os.path.join(
    PROJECT_ROOT, "assets", "font", "RobotoCondensed-Bold.ttf"
)
SOURCE_CREDIT_BOX = {
    "x": 70,
    "y": 165,
    "width": 760,
    "height": 58,
}


class SourceCreditError(RuntimeError):
    """Raised when a requested source credit cannot be rendered."""


def format_source_credit(source_name: str, *, max_chars: int = 64) -> str:
    """Return ``Nguồn: ...`` or an empty string when the name is missing."""
    clean_name = re.sub(r"\s+", " ", str(source_name or "")).strip()
    if not clean_name:
        return ""
    if len(clean_name) > max_chars:
        clean_name = clean_name[: max(1, max_chars - 1)].rstrip() + "…"
    return f"Nguồn: {clean_name}"


def _filter_path(path: str) -> str:
    return str(path).replace("\\", "/").replace(":", "\\:").replace("'", "\\'")


def _resolve_font(font_path: str = "") -> str:
    candidates = (
        str(font_path or "").strip(),
        DEFAULT_FONT_PATH,
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
        r"C:\Windows\Fonts\arialbd.ttf",
    )
    for candidate in candidates:
        if candidate and os.path.isfile(candidate):
            return os.path.abspath(candidate)
    raise SourceCreditError("SOURCE_CREDIT_FONT_MISSING")


def apply_source_credit(
    video_path: str,
    source_name: str,
    *,
    output_path: str = "",
    font_path: str = "",
    timeout: int = 600,
) -> str:
    """Burn ``Nguồn: {source_name}`` into the final MP4.

    When ``source_name`` is blank this is a no-op and ``video_path`` is
    returned unchanged.  Otherwise the function writes atomically and raises
    ``SourceCreditError`` on failure so an uncredited video is never uploaded
    accidentally.
    """
    credit_text = format_source_credit(source_name)
    if not credit_text:
        return video_path
    if not video_path or not os.path.isfile(video_path):
        raise SourceCreditError("SOURCE_CREDIT_INPUT_MISSING")

    resolved_font = _resolve_font(font_path)
    final_path = os.path.abspath(output_path or video_path)
    output_dir = os.path.dirname(final_path) or os.path.dirname(os.path.abspath(video_path))
    os.makedirs(output_dir, exist_ok=True)
    temp_output = os.path.join(
        output_dir,
        f".{os.path.splitext(os.path.basename(final_path))[0]}.source-credit-{uuid.uuid4().hex}.mp4",
    )
    text_file = ""
    try:
        with tempfile.NamedTemporaryFile(
            mode="w",
            encoding="utf-8",
            suffix=".txt",
            prefix="source-credit-",
            dir=output_dir,
            delete=False,
        ) as handle:
            handle.write(credit_text)
            text_file = handle.name

        drawtext = (
            "drawtext="
            f"fontfile='{_filter_path(resolved_font)}':"
            f"textfile='{_filter_path(text_file)}':"
            "expansion=none:reload=0:"
            "fontcolor=white:fontsize=34:"
            "bordercolor=black@0.90:borderw=1:"
            "box=1:boxcolor=black@0.55:boxborderw=10:"
            f"x={SOURCE_CREDIT_BOX['x']}:y={SOURCE_CREDIT_BOX['y']}:fix_bounds=1"
        )
        cmd = ffmpeg_command(
            "-hide_banner",
            "-loglevel",
            "error",
            "-y",
            "-i",
            video_path,
            "-vf",
            drawtext,
            "-map",
            "0:v:0",
            "-map",
            "0:a?",
            *FINAL_VIDEO_ARGS,
            "-c:a",
            "copy",
            *CLEAN_METADATA_ARGS,
            temp_output,
        )
        result = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
        if result.returncode != 0 or not os.path.isfile(temp_output) or os.path.getsize(temp_output) < 1024:
            detail = (result.stderr or result.stdout or "FFmpeg không tạo được video").strip()[-800:]
            raise SourceCreditError(f"SOURCE_CREDIT_RENDER_FAILED: {detail}")
        os.replace(temp_output, final_path)
        return final_path
    except subprocess.TimeoutExpired as exc:
        raise SourceCreditError("SOURCE_CREDIT_RENDER_TIMEOUT") from exc
    finally:
        for stale_path in (text_file, temp_output):
            if stale_path and os.path.exists(stale_path):
                try:
                    os.remove(stale_path)
                except OSError:
                    pass

