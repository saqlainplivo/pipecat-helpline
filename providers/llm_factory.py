from __future__ import annotations
from typing import TYPE_CHECKING

from loguru import logger

if TYPE_CHECKING:
    from config import Config
    from pipecat.processors.aggregators.llm_context import LLMContext


def _make_pair(svc, context):
    from pipecat.processors.aggregators.llm_response_universal import LLMContextAggregatorPair
    pair = LLMContextAggregatorPair(context)
    return svc, pair.user(), pair.assistant()


def _create_single(provider: str, config: "Config", context: "LLMContext"):
    if provider == "groq":
        from pipecat.services.groq.llm import GroqLLMService
        svc = GroqLLMService(api_key=config.groq_api_key, model=config.groq_model)
        return _make_pair(svc, context)

    if provider == "gemini":
        from pipecat.services.google.llm import GoogleLLMService
        svc = GoogleLLMService(api_key=config.google_api_key, model=config.gemini_model)
        return _make_pair(svc, context)

    if provider == "nemotron":
        from pipecat.services.nvidia.llm import NvidiaLLMService
        svc = NvidiaLLMService(
            api_key=config.nemotron_api_key,
            model=config.nemotron_model,
        )
        return _make_pair(svc, context)

    raise ValueError(f"Unknown LLM provider: {provider!r}")


def _has_key(config: "Config", provider: str) -> bool:
    return bool({"groq": config.groq_api_key, "gemini": config.google_api_key,
                 "nemotron": config.nemotron_api_key}.get(provider, ""))


def create_llm(config: "Config", context: "LLMContext"):
    """Returns (llm_service, user_aggregator, assistant_aggregator)."""
    if config.llm_provider != "auto":
        return _create_single(config.llm_provider, config, context)

    errors = []
    for provider in config.llm_chain():
        if not _has_key(config, provider):
            continue
        try:
            result = _create_single(provider, config, context)
            logger.info(f"LLM: using {provider}")
            return result
        except Exception as exc:
            logger.warning(f"LLM {provider} failed: {exc}")
            errors.append(str(exc))

    raise RuntimeError(f"No LLM provider initialised. Set GROQ_API_KEY, GOOGLE_API_KEY, or NEMOTRON_API_KEY. Errors: {errors}")
