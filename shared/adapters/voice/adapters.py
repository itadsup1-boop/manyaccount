"""Adapters wrapping ``shared.services.tts_api`` and ``shared.modules.whisper_transcriber``."""

from __future__ import annotations

from typing import Any

from shared.modules.whisper_transcriber import extract_transcript_from_media
from shared.services.tts_api import create_voice_full_pipeline, probe_audio_duration


class AdsupVoiceTTSAdapter:
    """Implements ``VoiceSynthesisPort`` using voice.adsup.vn TTS pipeline."""

    def synthesize(
        self,
        text: str,
        output_path: str,
        *,
        voice_id: str = "",
        speed: float = 1.0,
    ) -> dict[str, Any]:
        result = create_voice_full_pipeline(
            text=text,
            output_path=output_path,
            voice_id=voice_id,
            speed=speed,
        )
        if isinstance(result, dict):
            return result
        return {"ok": bool(result), "output_path": output_path}

    def probe_duration(self, audio_path: str) -> float:
        return float(probe_audio_duration(audio_path) or 0.0)


class WhisperTranscriberAdapter:
    """Implements ``TranscriptionPort`` using local faster-whisper."""

    def transcribe(self, media_path: str, *, language: str = "vi") -> str:
        return str(extract_transcript_from_media(media_path) or "")
