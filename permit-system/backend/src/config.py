"""Runtime settings (env driven). No statutory values live here - those belong in RuleSet config."""
from __future__ import annotations

import os
from dataclasses import dataclass, field


def _env(name: str, default: str) -> str:
    return os.environ.get(name, default)


@dataclass
class Settings:
    database_url: str = field(default_factory=lambda: _env("DATABASE_URL", "postgresql+psycopg://permit:permit@localhost:5432/permit"))
    redis_url: str = field(default_factory=lambda: _env("REDIS_URL", "redis://localhost:6379/0"))
    auth_mode: str = field(default_factory=lambda: _env("AUTH_MODE", "dev"))  # dev | google
    google_client_id: str = field(default_factory=lambda: _env("GOOGLE_CLIENT_ID", ""))
    workspace_mode: str = field(default_factory=lambda: _env("WORKSPACE_MODE", "mock"))  # mock | google
    llm_mode: str = field(default_factory=lambda: _env("LLM_MODE", "mock"))  # mock | live
    llm_provider: str = field(default_factory=lambda: _env("LLM_PROVIDER", "gemini"))  # gemini | litellm
    llm_model: str = field(default_factory=lambda: _env("LLM_MODEL", "gemini-3.5-flash-lite"))
    pool_dispatch_mode: str = field(default_factory=lambda: _env("POOL_DISPATCH_MODE", "queue"))  # inline | queue
    pool_hmac_secret: str = field(default_factory=lambda: _env("POOL_HMAC_SECRET", "dev-only-change-me"))
    orchestrator_url: str = field(default_factory=lambda: _env("ORCHESTRATOR_URL", "http://localhost:8000"))
    pii_key: str = field(default_factory=lambda: _env("PII_ENCRYPTION_KEY", "dev-only-pii-key-change-me"))
    pii_salt: str = field(default_factory=lambda: _env("PII_HASH_SALT", "dev-only-salt"))
    workspace_mock_dir: str = field(default_factory=lambda: _env("WORKSPACE_MOCK_DIR", ".workspace_mock"))
    # Base URL of the regulatory RAG service (rag/buildconnect_rag server); empty = regulation evidence off.
    regulation_rag_url: str = field(default_factory=lambda: _env("REGULATION_RAG_URL", ""))
    max_job_attempts: int = 5


_settings: Settings | None = None


def get_settings() -> Settings:
    global _settings
    if _settings is None:
        _settings = Settings()
    return _settings


def reset_settings(**overrides: object) -> Settings:
    global _settings
    _settings = Settings()
    for k, v in overrides.items():
        setattr(_settings, k, v)
    return _settings
