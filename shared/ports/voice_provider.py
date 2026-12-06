"""Port interfaces for Voice TTS synthesis and Whisper transcription."""

from __future__ import annotations

from typing import Any, Protocol, runtime_checkable


@runtime_checkable
class VoiceSynthesisPort(Protocol):
    """Synthesizes Vietnamese voiceover audio from validated script text."""

    def synthesize(
        self,
        text: str,
        output_path: str,
        *,
        voice_id: str = "",
        speed: float = 1.0,
    ) -> dict[str, Any]: ...

    def probe_duration(self, audio_path: str) -> float: ...


@runtime_checkable
class TranscriptionPort(Protocol):
    """Transcribes speech from audio/video files (Whisper)."""

    def transcribe(self, media_path: str, *, language: str = "vi") -> str: ...
