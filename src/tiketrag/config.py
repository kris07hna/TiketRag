"""Application configuration loaded from environment variables."""

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Runtime settings for TiketRag services and models."""

    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    neo4j_uri: str = "bolt://localhost:7687"
    neo4j_user: str = "neo4j"
    neo4j_password: str = "localdevpassword"

    qdrant_url: str = "http://localhost:6333"
    qdrant_collection_prefix: str = "tiketrag_passages"

    database_url: str = "postgresql://tiketrag:localdevpassword@localhost:5432/tiketrag"

    llm_provider: str = "deterministic"
    ollama_base_url: str = "http://localhost:11434"
    localai_base_url: str = "http://localhost:8080"
    embedding_model: str = "nomic-embed-text"
    llm_model: str = "qwen3-4b-uncensored-q4"
    index_version: str = "v1"

    plane_base_url: str = ""
    plane_api_key: str = ""
    plane_workspace_slug: str = ""
    plane_project_id: str = ""
    plane_project_key: str = "TKT"
