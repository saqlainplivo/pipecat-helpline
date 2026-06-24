from __future__ import annotations
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from config import Config


def create_stt(config: "Config"):
    """Return a Pipecat STT service based on STT_PROVIDER env var."""
    provider = config.stt_provider

    if provider == "sarvam":
        from pipecat.services.sarvam.stt import SarvamSTTService
        return SarvamSTTService(
            api_key=config.sarvam_api_key,
            model=config.sarvam_stt_model,
            # language="unknown" triggers Sarvam's auto language detection
            language="unknown",
        )

    if provider == "deepgram":
        from pipecat.services.deepgram.stt import DeepgramSTTService
        from deepgram import LiveOptions
        return DeepgramSTTService(
            api_key=config.deepgram_api_key,
            live_options=LiveOptions(
                model="nova-2",
                language="multi",
                smart_format=True,
                punctuate=True,
                detect_language=True,
            ),
        )

    raise ValueError(f"Unknown STT provider: {provider!r}. Valid: sarvam, deepgram")
