"""Shared FastAPI dependencies: settings, LLM provider, database repositories."""

from __future__ import annotations

from typing import Annotated

from fastapi import Depends

from app.core.config import Settings, get_settings
from app.llm.base import LLMProvider
from app.llm.factory import create_llm_provider
from app.storage.database import Database
from app.storage.repositories import AuditRepository, DocumentRepository, JourneyRepository


def get_database(settings: Annotated[Settings, Depends(get_settings)]) -> Database:
    """FastAPI dependency: provide a configured SQLite database."""
    return Database(settings.database_path)


def get_journey_repo(db: Annotated[Database, Depends(get_database)]) -> JourneyRepository:
    return JourneyRepository(db)


def get_document_repo(db: Annotated[Database, Depends(get_database)]) -> DocumentRepository:
    return DocumentRepository(db)


def get_audit_repo(db: Annotated[Database, Depends(get_database)]) -> AuditRepository:
    return AuditRepository(db)


def get_llm(settings: Annotated[Settings, Depends(get_settings)]) -> LLMProvider:
    """Provide an LLM provider based on configuration. Falls back to mock."""
    return create_llm_provider(settings)
