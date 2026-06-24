from __future__ import annotations
import re
from typing import TYPE_CHECKING

from pipecat.frames.frames import Frame, TranscriptionFrame, TTSUpdateSettingsFrame
from pipecat.processors.frame_processor import FrameProcessor, FrameDirection

if TYPE_CHECKING:
    from config import Config


# Unicode ranges for script detection
_DEVANAGARI = re.compile(r"[\u0900-\u097F]")
_TAMIL = re.compile(r"[\u0B80-\u0BFF]")


def _detect_language_from_text(text: str) -> str | None:
    """Infer language from Unicode script. Returns 'hi', 'ta', or None (ambiguous/English)."""
    if _DEVANAGARI.search(text):
        return "hi"
    if _TAMIL.search(text):
        return "ta"
    return None


class LanguageTracker(FrameProcessor):
    """Detects language from transcription frames and updates TTS voice on change."""

    def __init__(self, config: "Config", **kwargs):
        super().__init__(**kwargs)
        self._config = config
        self._current_language: str = "en"

    @property
    def current_language(self) -> str:
        return self._current_language

    async def process_frame(self, frame: Frame, direction: FrameDirection):
        await super().process_frame(frame, direction)

        if isinstance(frame, TranscriptionFrame) and direction == FrameDirection.DOWNSTREAM:
            detected = self._resolve_language(frame)
            if detected and detected != self._current_language:
                self._current_language = detected
                await self._emit_tts_update(detected)

        await self.push_frame(frame, direction)

    def _resolve_language(self, frame: TranscriptionFrame) -> str | None:
        # Prefer explicit language field if the STT service populated it
        frame_lang = getattr(frame, "language", None)
        if frame_lang:
            lang_str = str(frame_lang).lower()
            if "hi" in lang_str:
                return "hi"
            if "ta" in lang_str:
                return "ta"
            if "en" in lang_str:
                return "en"

        # Fall back to Unicode script detection on the transcript text
        return _detect_language_from_text(frame.text or "")

    async def _emit_tts_update(self, language: str):
        voice = self._config.sarvam_tts_voice_for(language)
        # TTSUpdateSettingsFrame carries provider-specific settings dict
        settings: dict = {}
        provider = self._config.tts_provider
        if provider == "sarvam":
            settings = {"voice": voice, "speaker": voice}
        elif provider == "elevenlabs":
            settings = {"voice_id": self._config.elevenlabs_voice_id}
        elif provider == "cartesia":
            settings = {"voice_id": self._config.cartesia_voice_id}

        await self.push_frame(TTSUpdateSettingsFrame(settings=settings), FrameDirection.DOWNSTREAM)
