"""Server-side configuration.

Every secret (database URL, signing keys, token pepper, LLM API key) is read from
environment variables only and wrapped in ``SecretStr`` so it never appears in
logs, reprs or error payloads. Nothing in this module is ever sent to clients.
"""
from __future__ import annotations

import json
from decimal import Decimal
from functools import lru_cache

from pydantic import Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

from app.services.matching import DEFAULT_WEIGHTS, validate_weights


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="RECYPHER_", extra="ignore", env_file=None)

    app_env: str = Field(default="development", pattern="^(development|test|staging|production)$")

    # --- secrets (required, no defaults) ---------------------------------
    database_url: SecretStr
    jwt_signing_key: SecretStr
    token_pepper: SecretStr          # HMAC key for refresh-token hashes, CSRF tokens, seller aliases

    # --- tokens / cookies ---------------------------------------------------
    jwt_issuer: str = "recypher-api"
    jwt_audience: str = "recypher-web"
    access_token_ttl_minutes: int = Field(default=10, ge=1, le=30)
    refresh_token_ttl_days: int = Field(default=7, ge=1, le=30)
    cookie_secure: bool = True       # must stay True outside local http development
    allowed_origins: list[str] = ["http://localhost:3000"]
    trust_proxy_headers: bool = False

    # --- LLM normalization (optional) ---------------------------------------
    llm_api_key: SecretStr | None = None
    llm_base_url: str = "https://api.openai.com/v1"
    llm_model: str | None = None
    llm_timeout_s: float = 20.0

    # --- routing ---------------------------------------------------------------
    osrm_url: str | None = None      # e.g. http://osrm:5000 ; unset => routing unavailable
    osrm_timeout_s: float = 6.0

    # --- matching / cost -----------------------------------------------------
    match_weights: dict[str, float] = Field(default_factory=lambda: dict(DEFAULT_WEIGHTS))
    default_freight_rate_inr_per_tkm: Decimal = Decimal("3.50")   # demonstration assumption
    sealed_distance_rounding_km: int = 5

    # --- uploads -------------------------------------------------------------------
    upload_dir: str = "/var/lib/recypher/uploads"
    max_upload_mb: int = 15

    @field_validator("jwt_signing_key", "token_pepper")
    @classmethod
    def _strong_key(cls, v: SecretStr) -> SecretStr:
        if len(v.get_secret_value().encode()) < 32:
            raise ValueError("must be at least 32 bytes of high-entropy secret material")
        return v

    @field_validator("match_weights", mode="before")
    @classmethod
    def _weights(cls, v):
        if isinstance(v, str):
            v = json.loads(v)
        return validate_weights(v)

    @field_validator("allowed_origins", mode="before")
    @classmethod
    def _origins(cls, v):
        if isinstance(v, str) and not v.strip().startswith("["):
            return [o.strip() for o in v.split(",") if o.strip()]
        return v

    @property
    def is_production(self) -> bool:
        return self.app_env == "production"

    @property
    def llm_enabled(self) -> bool:
        return bool(self.llm_api_key and self.llm_api_key.get_secret_value() and self.llm_model)


@lru_cache
def get_settings() -> Settings:
    s = Settings()  # type: ignore[call-arg]
    if s.is_production and not s.cookie_secure:
        raise RuntimeError("RECYPHER_COOKIE_SECURE must be true in production")
    return s
