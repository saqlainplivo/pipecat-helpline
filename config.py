import os
from dataclasses import dataclass, field
from dotenv import load_dotenv

load_dotenv()


@dataclass
class Config:
    # Plivo
    plivo_auth_id: str = field(default_factory=lambda: os.environ["PLIVO_AUTH_ID"])
    plivo_auth_token: str = field(default_factory=lambda: os.environ["PLIVO_AUTH_TOKEN"])
    bot_ws_url: str = field(default_factory=lambda: os.getenv("BOT_WS_URL", "wss://localhost:8000/ws"))
    plivo_from_number: str = field(default_factory=lambda: os.getenv("PLIVO_FROM_NUMBER", ""))

    # STT
    stt_provider: str = field(default_factory=lambda: os.getenv("STT_PROVIDER", "sarvam").lower())
    sarvam_api_key: str = field(default_factory=lambda: os.getenv("SARVAM_API_KEY", ""))
    sarvam_stt_model: str = field(default_factory=lambda: os.getenv("SARVAM_STT_MODEL", "saarika:v2.5"))
    deepgram_api_key: str = field(default_factory=lambda: os.getenv("DEEPGRAM_API_KEY", ""))

    # TTS — chain: elevenlabs → sarvam → gemini_tts → edge_tts
    # Set TTS_PROVIDER=auto to use the chain, or pin a specific provider name.
    tts_provider: str = field(default_factory=lambda: os.getenv("TTS_PROVIDER", "auto").lower())
    tts_provider_chain: str = field(default_factory=lambda: os.getenv("TTS_PROVIDER_CHAIN", "elevenlabs,sarvam,gemini_tts,edge_tts"))
    sarvam_tts_model: str = field(default_factory=lambda: os.getenv("SARVAM_TTS_MODEL", "bulbul:v3"))
    sarvam_tts_voice_hi: str = field(default_factory=lambda: os.getenv("SARVAM_TTS_VOICE_HI", "meera"))
    sarvam_tts_voice_ta: str = field(default_factory=lambda: os.getenv("SARVAM_TTS_VOICE_TA", "anushka"))
    sarvam_tts_voice_en: str = field(default_factory=lambda: os.getenv("SARVAM_TTS_VOICE_EN", "pavithra"))
    elevenlabs_api_key: str = field(default_factory=lambda: os.getenv("ELEVENLABS_API_KEY", ""))
    elevenlabs_voice_id: str = field(default_factory=lambda: os.getenv("ELEVENLABS_VOICE_ID", ""))
    cartesia_api_key: str = field(default_factory=lambda: os.getenv("CARTESIA_API_KEY", ""))
    cartesia_voice_id: str = field(default_factory=lambda: os.getenv("CARTESIA_VOICE_ID", ""))
    cartesia_model: str = field(default_factory=lambda: os.getenv("CARTESIA_MODEL", "sonic-english"))
    gemini_tts_voice: str = field(default_factory=lambda: os.getenv("GEMINI_TTS_VOICE", "en-US-Standard-C"))
    edge_tts_voice: str = field(default_factory=lambda: os.getenv("EDGE_TTS_VOICE", "en-US-AriaNeural"))

    # LLM — chain: groq → gemini → nemotron
    # Set LLM_PROVIDER=auto to use the chain, or pin a specific provider name.
    llm_provider: str = field(default_factory=lambda: os.getenv("LLM_PROVIDER", "auto").lower())
    llm_provider_chain: str = field(default_factory=lambda: os.getenv("LLM_PROVIDER_CHAIN", "groq,gemini,nemotron"))

    # Groq (primary LLM)
    groq_api_key: str = field(default_factory=lambda: os.getenv("GROQ_API_KEY", ""))
    groq_model: str = field(default_factory=lambda: os.getenv("GROQ_MODEL", "llama-3.3-70b-versatile"))

    # Gemini (secondary LLM + TTS)
    google_api_key: str = field(default_factory=lambda: os.getenv("GOOGLE_API_KEY", ""))
    gemini_model: str = field(default_factory=lambda: os.getenv("GEMINI_MODEL", "gemini-2.0-flash-001"))

    # Nemotron via NVIDIA NIM (tertiary LLM — OpenAI-compatible endpoint)
    nemotron_api_key: str = field(default_factory=lambda: os.getenv("NEMOTRON_API_KEY", ""))
    nemotron_model: str = field(default_factory=lambda: os.getenv("NEMOTRON_MODEL", "nvidia/llama-3.1-nemotron-70b-instruct"))
    nemotron_base_url: str = field(default_factory=lambda: os.getenv("NEMOTRON_BASE_URL", "https://integrate.api.nvidia.com/v1"))

    # Server
    port: int = field(default_factory=lambda: int(os.getenv("PORT", "8000")))
    log_dir: str = field(default_factory=lambda: os.getenv("LOG_DIR", "logs"))

    def sarvam_tts_voice_for(self, language: str) -> str:
        mapping = {"hi": self.sarvam_tts_voice_hi, "ta": self.sarvam_tts_voice_ta, "en": self.sarvam_tts_voice_en}
        return mapping.get(language, self.sarvam_tts_voice_en)

    def llm_chain(self) -> list[str]:
        return [p.strip() for p in self.llm_provider_chain.split(",") if p.strip()]

    def tts_chain(self) -> list[str]:
        return [p.strip() for p in self.tts_provider_chain.split(",") if p.strip()]


_config: Config | None = None


def get_config() -> Config:
    global _config
    if _config is None:
        _config = Config()
    return _config
