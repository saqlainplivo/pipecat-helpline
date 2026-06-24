from __future__ import annotations
from typing import TYPE_CHECKING

from loguru import logger

if TYPE_CHECKING:
    from config import Config

_PLIVO_SAMPLE_RATE = 8000


def _create_single(provider: str, config: "Config", language: str):
    if provider == "elevenlabs":
        from pipecat.services.elevenlabs.tts import ElevenLabsTTSService
        return ElevenLabsTTSService(
            api_key=config.elevenlabs_api_key,
            voice_id=config.elevenlabs_voice_id,
            model="eleven_turbo_v2_5",
            output_format="pcm_8000",
        )

    if provider == "sarvam":
        from pipecat.services.sarvam.tts import SarvamTTSService
        return SarvamTTSService(
            api_key=config.sarvam_api_key,
            model=config.sarvam_tts_model,
            voice_id=config.sarvam_tts_voice_for(language),
            sample_rate=_PLIVO_SAMPLE_RATE,
        )

    if provider == "cartesia":
        from pipecat.services.cartesia.tts import CartesiaTTSService
        return CartesiaTTSService(
            api_key=config.cartesia_api_key,
            voice_id=config.cartesia_voice_id,
            model=config.cartesia_model,
            sample_rate=_PLIVO_SAMPLE_RATE,
        )

    if provider == "gemini_tts":
        from pipecat.services.google.tts import GoogleTTSService
        return GoogleTTSService(
            api_key=config.google_api_key,
            voice_id=config.gemini_tts_voice,
            sample_rate=_PLIVO_SAMPLE_RATE,
        )

    if provider == "edge_tts":
        from pipecat.services.edge_tts import EdgeTTSService
        return EdgeTTSService(voice=config.edge_tts_voice, sample_rate=_PLIVO_SAMPLE_RATE)

    raise ValueError(f"Unknown TTS provider: {provider!r}")


def _has_key(config: "Config", provider: str) -> bool:
    return bool({"elevenlabs": config.elevenlabs_api_key, "sarvam": config.sarvam_api_key,
                 "cartesia": config.cartesia_api_key, "gemini_tts": config.google_api_key,
                 "edge_tts": "yes"}.get(provider, ""))


def create_tts(config: "Config", language: str = "en"):
    if config.tts_provider != "auto":
        return _create_single(config.tts_provider, config, language)

    errors = []
    for provider in config.tts_chain():
        if not _has_key(config, provider):
            continue
        try:
            result = _create_single(provider, config, language)
            logger.info(f"TTS: using {provider}")
            return result
        except Exception as exc:
            logger.warning(f"TTS {provider} failed: {exc}")
            errors.append(str(exc))

    raise RuntimeError(f"No TTS provider initialised. Set ELEVENLABS_API_KEY, SARVAM_API_KEY, or GOOGLE_API_KEY. Errors: {errors}")
