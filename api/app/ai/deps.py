from app.ai.providers import AIProvider, get_provider
from app.config import get_settings


def get_ai_provider() -> AIProvider:
    return get_provider(get_settings())
