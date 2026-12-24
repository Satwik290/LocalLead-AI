from app.core.config import get_settings
from app.integrations.llm.base import LLM


def make_llm() -> LLM:
    settings = get_settings()
    if not settings.llm_api_key:
        raise RuntimeError("LLM_API_KEY is not set: add your free key to .env")
    from app.integrations.llm.gemini import GeminiLLM

    return GeminiLLM(settings.llm_api_key, settings.llm_model, settings.llm_min_interval_seconds)
