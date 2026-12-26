from langchain_openrouter import ChatOpenRouter

from backend.config import settings

OPENROUTER_BASE_URL = "https://openrouter.ai/api/v1"


def get_llm(temperature: float = 0.0) -> ChatOpenRouter:
    if not settings.openrouter_api_key:
        raise RuntimeError("OPENROUTER_API_KEY is not set in .env")
    if not settings.llm_model:
        raise RuntimeError("LLM_MODEL is not set in .env")

    return ChatOpenRouter(
        model=settings.llm_model,
        api_key=settings.openrouter_api_key,
        base_url=OPENROUTER_BASE_URL,
        temperature=temperature,
    )