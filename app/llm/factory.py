"""Factory for creating LLM providers based on configuration.

Supports: mock, ollama (local), openai, anthropic, gemini.
Cloud providers are lazy-imported so the app runs without their SDKs.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from app.core.config import Settings, get_settings
from app.llm.base import LLMProvider
from app.llm.mock_provider import MockProvider

if TYPE_CHECKING:
    from fastapi import Request


def create_llm_provider(settings: Settings | None = None) -> LLMProvider:
    """Create and return the appropriate LLM provider based on config.

    The provider is selected via the `LLM_PROVIDER` env var:
    - "mock" (default): Deterministic regex-based extraction, 100% offline.
    - "ollama": Local model via Ollama API (http://localhost:11434).
    - "openai": OpenAI GPT models (requires OPENAI_API_KEY).
    - "anthropic": Anthropic Claude models (requires ANTHROPIC_API_KEY).
    - "gemini": Google Gemini models (requires GEMINI_API_KEY).
    """
    if settings is None:
        settings = get_settings()

    provider = settings.llm_provider.lower().strip()

    if provider == "mock" or not provider:
        return MockProvider()

    if provider == "ollama":
        from app.llm.ollama_provider import OllamaProvider

        return OllamaProvider(
            base_url=settings.ollama_base_url,
            model=settings.ollama_model or "llama3.2",
        )

    if provider == "openai":
        from app.llm.openai_provider import OpenAIProvider

        if not settings.openai_api_key:
            raise RuntimeError(
                "OPENAI_API_KEY is not set. Set it in your .env file or switch to LLM_PROVIDER=mock."
            )
        return OpenAIProvider(
            api_key=settings.openai_api_key,
            model=settings.llm_model or "gpt-4o-mini",
        )

    if provider == "anthropic":
        from app.llm.anthropic_provider import AnthropicProvider

        if not settings.anthropic_api_key:
            raise RuntimeError(
                "ANTHROPIC_API_KEY is not set. Set it in your .env file or switch to LLM_PROVIDER=mock."
            )
        return AnthropicProvider(
            api_key=settings.anthropic_api_key,
            model=settings.llm_model or "claude-3-5-sonnet-20241022",
        )

    if provider == "gemini":
        from app.llm.gemini_provider import GeminiProvider

        if not settings.gemini_api_key:
            raise RuntimeError(
                "GEMINI_API_KEY is not set. Set it in your .env file or switch to LLM_PROVIDER=mock."
            )
        return GeminiProvider(
            api_key=settings.gemini_api_key,
            model=settings.llm_model or "gemini-2.0-flash",
        )

    raise ValueError(
        f"Unknown LLM provider: {provider}. Supported: mock, ollama, openai, anthropic, gemini."
    )


def get_llm_provider() -> LLMProvider:
    """FastAPI dependency: get the configured LLM provider (cached per-process)."""
    return create_llm_provider()
