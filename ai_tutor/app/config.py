"""Environment-based configuration via pydantic-settings."""

from __future__ import annotations

from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Application settings loaded from environment / .env."""

    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    # OpenAI
    openai_api_key: str = ""
    openai_model: str = "gpt-4o"

    # Search providers (optional; missing keys => provider skipped)
    google_api_key: str = ""
    google_cse_id: str = ""
    bing_api_key: str = ""
    ncbi_tool_email: str = "ai-tutor-demo@example.com"

    # Performance / safety
    search_timeout_s: float = 5.0
    max_search_results: int = 8
    rate_limit_per_minute: int = 30

    # Redis (for distributed rate limiting and caching)
    redis_url: str = ""  # Empty = skip Redis, use in-memory fallback
    redis_cache_ttl: int = 3600  # Cache TTL in seconds (1 hour)
    redis_rate_limit_ttl: int = 60  # Rate limit window in seconds (1 minute)

    # Database
    db_path: str = "ai_tutor.db"

    # API authorization (hosted demo). If set, all /api routes require X-API-Key.
    api_key: str = ""
    allowed_origin: str = ""
    # Comma-separated proxy IPs allowed to set X-Forwarded-For (empty = ignore XFF).
    trusted_proxies: str = ""

    @property
    def auth_enabled(self) -> bool:
        return bool(self.api_key)

    def validate_secure_defaults(self) -> None:
        """Fail fast on an insecure production configuration.

        If API-key auth is enabled, CORS must be locked to a specific origin.
        Leaving ALLOWED_ORIGIN empty while auth is on yields CORS '*' plus a
        required key, which is contradictory/unsafe; we refuse to start.
        """
        if self.auth_enabled and not self.allowed_origin:
            raise ValueError(
                "Insecure config: API_KEY is set but ALLOWED_ORIGIN is empty. "
                "Set ALLOWED_ORIGIN to your demo origin (CORS is otherwise '*')."
            )

    def model_post_init(self, __context: object) -> None:
        self.validate_secure_defaults()

    @property
    def has_openai(self) -> bool:
        return bool(self.openai_api_key)

    @property
    def has_redis(self) -> bool:
        return bool(self.redis_url)

    def enabled_search_providers(self) -> list[str]:
        """Return names of providers that have the required credentials."""
        enabled: list[str] = []
        if self.google_api_key and self.google_cse_id:
            enabled.append("google")
        if self.bing_api_key:
            enabled.append("bing")
        # NCBI E-utilities require no key; always available.
        enabled.append("pubmed")
        return enabled


@lru_cache
def get_settings() -> Settings:
    """Cached settings singleton."""
    return Settings()
