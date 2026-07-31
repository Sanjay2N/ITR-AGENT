"""Type definitions for LLM provider abstraction."""

from __future__ import annotations

from enum import Enum
from typing import Any

from pydantic import BaseModel, Field


class LLMRole(str, Enum):
    SYSTEM = "system"
    USER = "user"
    ASSISTANT = "assistant"


class LLMMessage(BaseModel):
    role: LLMRole
    content: str


class LLMTokenUsage(BaseModel):
    prompt_tokens: int = 0
    completion_tokens: int = 0
    total_tokens: int = 0


class LLMResponse(BaseModel):
    content: str
    usage: LLMTokenUsage = Field(default_factory=LLMTokenUsage)
    model: str = "unknown"
    finish_reason: str = "stop"


class ExtractionResult(BaseModel):
    """Result of an extraction attempt, including confidence and provenance."""

    data: dict[str, Any]
    confidence: float = 0.0
    schema_type: str
    usage: LLMTokenUsage = Field(default_factory=LLMTokenUsage)
    raw_response: str | None = None
    low_confidence_reason: str | None = None
