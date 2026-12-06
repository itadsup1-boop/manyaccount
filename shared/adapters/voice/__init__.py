"""Voice TTS & Whisper transcription adapters implementing ``shared.ports.voice_provider``."""

from shared.adapters.voice.adapters import AdsupVoiceTTSAdapter, WhisperTranscriberAdapter

__all__ = ["AdsupVoiceTTSAdapter", "WhisperTranscriberAdapter"]
