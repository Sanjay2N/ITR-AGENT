from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    app_env: str = "development"
    app_debug: bool = True
    allowed_origins: list[str] = ["http://localhost:8000"]

    database_path: str = "./data/itr-agent.db"
    document_storage_path: str = "./data/input"
    max_upload_bytes: int = 10 * 1024 * 1024
    assessment_year: str = "2026-27"

    llm_provider: str = "mock"  # mock | openai | anthropic | gemini | ollama
    llm_model: str = ""
    openai_api_key: str = ""
    anthropic_api_key: str = ""
    gemini_api_key: str = ""

    ollama_base_url: str = "http://localhost:11434"
    ollama_model: str = "llama3.2"

    vector_db: str = ""  # qdrant | chroma | (empty = disabled)
    embedding_model: str = "sentence-transformers/all-MiniLM-L6-v2"

    llm_max_input_chars: int = 8000
    llm_max_retries: int = 3
    llm_temperature: float = 0.0


@lru_cache
def get_settings() -> Settings:
    return Settings()
