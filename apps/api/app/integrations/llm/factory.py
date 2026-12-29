from functools import lru_cache

from app.core.config import get_settings
from app.integrations.llm.base import LLM


@lru_cache
def tracer():
    """One client per process; it sends in the background and flushes on exit."""
    from langfuse import Langfuse

    settings = get_settings()
    return Langfuse(
        public_key=settings.langfuse_public_key,
        secret_key=settings.langfuse_secret_key,
        base_url=settings.langfuse_base_url,
    )


def make_llm() -> LLM:
    llm = _providers()
    settings = get_settings()
    if not (settings.langfuse_public_key and settings.langfuse_secret_key):
        return llm
    from app.integrations.llm.traced import TracedLLM

    return TracedLLM(llm, tracer())


def _providers() -> LLM:
    settings = get_settings()
    if not settings.llm_api_key:
        raise RuntimeError("LLM_API_KEY is not set: add your free key to .env")
    from app.integrations.llm.gemini import GeminiLLM

    llm = GeminiLLM(settings.llm_api_key, settings.llm_model, settings.llm_min_interval_seconds)
    if not (settings.openrouter_api_key and settings.llm_fallback_model):
        return llm
    from app.integrations.llm.fallback import FallbackLLM
    from app.integrations.llm.openrouter import OpenRouterLLM

    backup = OpenRouterLLM(settings.openrouter_api_key, settings.llm_fallback_model)
    return FallbackLLM(llm, backup)
