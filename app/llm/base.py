"""Abstract base class for LLM providers.

All providers implement a single interface: extract structured data
from text using a Pydantic schema. This ensures the LLM never does
math — it only converts unstructured text to typed JSON.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Any, TypeVar

from pydantic import BaseModel

from app.llm.types import LLMResponse, LLMTokenUsage

T = TypeVar("T", bound=BaseModel)


class LLMProvider(ABC):
    """Provider-agnostic LLM interface.

    Each provider must:
    1. Return JSON that validates against the requested Pydantic schema
    2. Use temperature=0 for deterministic output
    3. Use JSON mode / structured output when available
    4. Bound input text to prevent prompt injection from long documents
    """

    @property
    @abstractmethod
    def model_name(self) -> str:
        """Return the model identifier (e.g. 'gpt-4o', 'llama3.2')."""

    @property
    @abstractmethod
    def max_context_tokens(self) -> int:
        """Maximum context window in tokens."""

    @property
    @abstractmethod
    def token_usage(self) -> LLMTokenUsage:
        """Cumulative token usage across all calls."""

    @abstractmethod
    async def chat(
        self,
        messages: list[Any],
        temperature: float = 0.0,
        max_tokens: int | None = None,
    ) -> LLMResponse:
        """Send a chat completion request and return the response."""

    @abstractmethod
    async def extract(
        self,
        schema: type[T],
        text: str,
        context: str = "",
        max_retries: int = 3,
    ) -> T:
        """Extract structured data from text, validated against the Pydantic schema.

        Parameters
        ----------
        schema : type[T]
            The Pydantic model class to validate against.
        text : str
            The document text to extract from.
        context : str
            Additional context about what to extract (document type, etc.).
        max_retries : int
            Number of retry attempts on validation failure.

        Returns
        -------
        T
            An instance of the schema, validated.
        """

    @abstractmethod
    def supports_json_mode(self) -> bool:
        """Whether this provider supports native JSON/structured output mode."""
