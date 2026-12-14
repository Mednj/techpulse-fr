"""Application settings, read from environment variables and an optional `.env` file."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """All configuration in one place. Every field maps to an upper-case env var."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # --- France Travail (Offres d'emploi API v2) ---
    ft_client_id: str | None = None
    ft_client_secret: SecretStr | None = None
    # Endpoint moved from entreprise.francetravail.fr in 2026 (France Travail docs, 4.1).
    ft_auth_url: str = (
        "https://authentification-partenaire.francetravail.io/connexion/oauth2/access_token"
        "?realm=%2Fpartenaire"
    )
    ft_scope: str = "api_offresdemploiv2 o2dsoffre"
    ft_api_base_url: str = "https://api.francetravail.io/partenaire/offresdemploi/v2"
    ft_contract_types: str = "CDI"
    """Comma-separated France Travail `typeContrat` codes kept in scope."""

    # --- Adzuna (interim source, ADR 010) ---
    adzuna_app_id: str | None = None
    adzuna_app_key: SecretStr | None = None
    adzuna_base_url: str = "https://api.adzuna.com/v1/api/jobs/fr"
    adzuna_max_calls_per_day: int = 0
    """0 = Adzuna switched off (no free tier, ADR 010): nothing calls the API."""
    adzuna_results_per_page: int = 50

    # --- Local LLM (Ollama) ---
    ollama_host: str = "http://localhost:11434"
    ollama_model: str = "qwen2.5:1.5b"
    llm_max_offers_per_run: int = 200
    llm_time_budget_min: int = 60

    # --- Storage ---
    warehouse_path: Path = Path("data/warehouse.duckdb")
    bronze_path: Path = Path("data/bronze")
    """Raw offers as the sources returned them. Deleted after 12 months (privacy policy)."""
    state_path: Path = Path("data/state")
    """Small run state, e.g. API calls used today."""
    dlt_pipelines_dir: Path | None = None
    """Where dlt keeps its working files. None = dlt's default (~/.dlt/pipelines)."""

    # --- Alerts (Telegram) ---
    telegram_bot_token: SecretStr | None = None
    telegram_chat_id: str | None = None

    # --- Publishing (Cloudflare R2, S3-compatible) ---
    r2_account_id: str | None = None
    r2_access_key_id: str | None = None
    r2_secret_access_key: SecretStr | None = None
    r2_public_bucket: str | None = None
    r2_backup_bucket: str | None = None

    @property
    def contract_types(self) -> list[str]:
        """`ft_contract_types` as a clean, upper-case list, e.g. ``["CDI"]``."""
        return [c.strip().upper() for c in self.ft_contract_types.split(",") if c.strip()]

    @property
    def has_ft_credentials(self) -> bool:
        return bool(self.ft_client_id and self.ft_client_secret)

    @property
    def has_adzuna_credentials(self) -> bool:
        return bool(
            self.adzuna_app_id and self.adzuna_app_key and self.adzuna_app_key.get_secret_value()
        )


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Cached settings for the running process."""
    return Settings()
