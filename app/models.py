from langchain_core.language_models import BaseChatModel
from langchain_ollama import ChatOllama
from langchain_openai import ChatOpenAI

from app.config import Provider, Settings


class ProviderConfigurationError(ValueError):
    pass


def build_model(settings: Settings, provider: Provider) -> BaseChatModel:
    if provider == "ollama":
        return ChatOllama(
            base_url=settings.ollama_base_url,
            model=settings.ollama_model,
            temperature=0,
            num_ctx=4096,
            num_predict=600,
            client_kwargs={"timeout": settings.model_timeout_seconds},
        )
    if provider == "openai":
        if not settings.openai_api_key.get_secret_value():
            raise ProviderConfigurationError("Set OPENAI_API_KEY on the server to use OpenAI")
        return ChatOpenAI(
            model=settings.openai_model,
            api_key=settings.openai_api_key,
            use_responses_api=True,
            reasoning={"effort": "none"},
            max_tokens=700,
            timeout=settings.model_timeout_seconds,
            max_retries=1,
        )
    raise ProviderConfigurationError("Demo mode does not construct an LLM")
