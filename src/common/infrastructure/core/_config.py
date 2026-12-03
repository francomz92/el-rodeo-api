import logging
from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import PositiveInt, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

from src.common.domain.types import EnvironmentType

# Valores SECRET débiles conocidos que nunca deberían usarse fuera de desarrollo.
_WEAK_SECRETS: set[str] = {
    "change-me-to-a-secure-random-secret",
    "change-me",
    "secret",
    "password",
    "default",
    "my-secret",
    "my_secret",
    "mysecret",
    "change_me",
    "changeme",
}


class Settings(BaseSettings):
    ENVIRONMENT: EnvironmentType = EnvironmentType.DEVELOPMENT  # development, staging, production
    TERM_OF_SERVICE_URL: str = "https://el-rodeo-api.com/terms-of-service"
    CORS_ORIGINS: list[str] = ["http://localhost:5173"]
    ALLOWED_ORIGINS: list[str] = ["http://localhost:5173"]  # compatibilidad hacia atrás — reemplazado por CORS_ORIGINS
    ALLOWED_HEADERS: list[str] = ["*"]
    TRUSTED_HOSTS: list[str] = ["*"]
    DB_URL: str
    SECRET: str
    JWT_ALGORITHM: str
    SMTP_SERVER: str
    SMTP_PORT: PositiveInt
    SMTP_USER: str
    SMTP_PASSWORD: str
    DOMAIN: str
    BROKER_URL: str
    RESULT_BACKEND_URL: str
    REDIS_URL: str
    WORKERS: PositiveInt = 1

    # ── Pool de conexiones a la base de datos ─────────────────────────────────
    DB_POOL_RECYCLE: PositiveInt

    # ── Seguridad / Rate limit ────────────────────────────────────────────────
    COOKIE_DOMAIN: str
    COOKIE_SECURE: bool = True
    RATE_LIMIT_DEFAULT: str = "100/minute"
    RATE_LIMIT_LOGIN: str = "5/minute"
    RATE_LIMIT_REGISTER: str = "3/minute"
    RATE_LIMIT_PASSWORD_CHANGE: str = "3/minute"
    RATE_LIMIT_REFRESH: str = "10/minute"
    ENABLE_RATE_LIMIT: bool = True
    MAX_REQUEST_BODY_SIZE: PositiveInt = 10_485_760  # 10 MB
    CSP_DIRECTIVES_ENABLED: bool = True
    CSP_DEFAULT_SRC: str = "'self'"
    CSP_DIRECTIVES: dict[str, str] = {
        "default-src": "'self'",
        "script-src": "'self'",
        "style-src": "'self'",
        "img-src": "'self' data:",
        "connect-src": "'self'",
        "base-uri": "'self'",
        "form-action": "'self'",
    }
    HSTS_MAX_AGE: PositiveInt = 31536000
    ACCESS_TOKEN_EXPIRE_MINUTES: PositiveInt = 15
    REFRESH_TOKEN_EXPIRE_DAYS: PositiveInt = 7
    WS_TOKEN_EXPIRE_MINUTES: PositiveInt = 5

    # ── Auditoría / Retención de datos ────────────────────────────────────────
    AUDIT_RETENTION_DAYS: PositiveInt = 180

    # ── Facturación / Suscripción ─────────────────────────────────────────────
    TRIAL_DAYS: PositiveInt = 14
    MP_ACCESS_TOKEN: str = ""
    MP_WEBHOOK_SECRET: str = ""
    MP_WEBHOOK_URL: str = ""
    FRONTEND_URL: str = "http://localhost:3000"

    # ── Observabilidad ────────────────────────────────────────────────────────
    LOG_LEVEL: str = "DEBUG"
    LOG_FORMAT: Literal["text", "json"] = "text"
    LOG_DIR: Path = Path("logs")
    PROMETHEUS_ENABLED: bool = False
    OBSERVABILITY_MIDDLEWARE_ENABLED: bool = True

    # ── Refuerzo de seguridad ─────────────────────────────────────────────────
    DEBUG: bool = True
    SANITIZE_QUERY_KEYS: list[str] = [
        "password",
        "token",
        "secret",
        "key",
        "api_key",
        "access_token",
        "refresh_token",
    ]

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
    )

    @field_validator("SECRET", mode="after")
    @classmethod
    def _validate_secret(cls, v: str, info) -> str:
        """Valida la longitud mínima de SECRET y rechaza los valores débiles conocidos."""
        if info.data.get("ENVIRONMENT") != EnvironmentType.DEVELOPMENT:
            if len(v) < 32:
                raise ValueError(f"SECRET must be at least 32 characters (got {len(v)})")
            if v.lower() in _WEAK_SECRETS:
                raise ValueError("SECRET contains a known weak value — use a strong random key instead")
        return v

    @model_validator(mode="after")
    def _check_debug_not_in_production(self) -> "Settings":
        """Impide DEBUG=True en entornos que no son de desarrollo."""
        if self.ENVIRONMENT != EnvironmentType.DEVELOPMENT and self.DEBUG:
            raise ValueError("DEBUG must not be True when ENVIRONMENT is not 'development'")
        return self

    @model_validator(mode="after")
    def _check_wildcard_in_production(self) -> "Settings":
        if self.ENVIRONMENT != EnvironmentType.DEVELOPMENT:
            if "*" in self.CORS_ORIGINS:
                raise ValueError(
                    "CORS_ORIGINS contains '*' in non-development environment — this is insecure. Set explicit origins in production."
                )
            if "*" in self.TRUSTED_HOSTS:
                raise ValueError(
                    "TRUSTED_HOSTS contains '*' in non-development environment — this is insecure. "
                    "Set explicit allowed hosts in production."
                )
        return self

    @model_validator(mode="after")
    def _check_csp_directives(self) -> "Settings":
        if self.ENVIRONMENT != EnvironmentType.DEVELOPMENT:
            if not self.CSP_DIRECTIVES_ENABLED:
                logging.getLogger(__name__).warning("CSP is disabled in %s", self.ENVIRONMENT)
            elif not self.CSP_DIRECTIVES:
                raise ValueError("CSP_DIRECTIVES_ENABLED is True but CSP_DIRECTIVES is not set")
        return self

    @property
    def EXTRA_APP_CONFIG(self) -> dict:
        return {
            "debug": self.DEBUG,
            "title": "El Rodeo API",
            "summary": "API para la gestión de El Rodeo, un gestor de ganado y finanzas para pequeños productores",
            "redirect_slashes": True,
            "terms_of_service": self.TERM_OF_SERVICE_URL,
            "openapi_url": "/openapi.json" if self.DEBUG else None,
            "docs_url": "/docs" if self.DEBUG else None,
        }


@lru_cache
def _get_settings() -> Settings:
    return Settings()  # type: ignore


settings = _get_settings()
