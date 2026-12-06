"""Pure domain package for Rendering timeline, safe zones, encoding presets, and Video QA.

Exposes canonical rendering domain modules from ``shared.core.video`` under the
target ``shared.core.rendering`` bounded context while keeping ``shared.core.video``
100% backward compatible via Strangler re-exports.
"""

from shared.core.video import (
    beat_timeline,
    ffmpeg_utils,
    frame_detector,
    safe_zone,
    video_encoding,
    video_qa,
)

__all__ = [
    "beat_timeline",
    "ffmpeg_utils",
    "frame_detector",
    "safe_zone",
    "video_encoding",
    "video_qa",
]
