"""Settings, read from environment variables (see README and .env.example)."""

from __future__ import annotations

import os
import secrets
from dataclasses import dataclass, field
from typing import Mapping as TMapping

from sqlanon.keywords import DEFAULT_ALLOWLIST
from sqlanon.sanity import HAVE_SQLGLOT


MIN_SECRET_KEY_LENGTH = 32


class ConfigError(RuntimeError):
    """Invalid or missing configuration. Messages never contain secret values."""


def _bool(v: str | None, default: bool) -> bool:
    if v is None or v.strip() == "":
        return default
    return v.strip().lower() in ("1", "true", "yes", "on")


def _int(env: TMapping[str, str], name: str, default: int) -> int:
    raw = env.get(name)
    if raw is None or raw.strip() == "":
        return default
    try:
        return int(raw)
    except ValueError:
        raise ConfigError(f"{name} must be an integer.") from None


def _float(env: TMapping[str, str], name: str, default: float) -> float:
    raw = env.get(name)
    if raw is None or raw.strip() == "":
        return default
    try:
        return float(raw)
    except ValueError:
        raise ConfigError(f"{name} must be a number.") from None


@dataclass
class Config:
    SECRET_KEY: str = ""
    ENV: str = "production"  # "production" or "development"
    MAX_CONTENT_LENGTH: int = 10 * 1024 * 1024
    SESSION_TTL_HOURS: float = 8.0
    # None means: secure cookies in production, plain cookies in development.
    SESSION_COOKIE_SECURE: bool | None = None
    ALLOWLIST: tuple[str, ...] = field(default_factory=lambda: tuple(DEFAULT_ALLOWLIST))
    ANONYMIZE_NUMBERS: bool = False
    ANONYMIZE_ALIASES: bool = True
    ENABLE_SQLGLOT_CHECK: bool = HAVE_SQLGLOT
    # The sqlglot check is advisory and slow on big inputs: skip it above this size.
    SQLGLOT_MAX_CHARS: int = 200_000
    # PostgreSQL in production, e.g. postgresql+psycopg://user:pass@db:5432/sqlanon
    DATABASE_URL: str = ""
    # Fernet key(s), comma-separated: the first encrypts, all decrypt (rotation). Not in the DB.
    DATA_ENCRYPTION_KEY: str = ""
    STORE_MAPPINGS: bool = True
    JOB_RETENTION_DAYS: int = 30
    LOGIN_MAX_FAILURES: int = 5
    LOGIN_LOCK_MINUTES: int = 15
    # Upcoming: semantic naming through an INTERNAL AI service (see app/semantic.py and
    # docs/semantic-naming-service.md). Off by default; the feature is not active in this version.
    SEMANTIC_NAMING_ENABLED: bool = False
    SEMANTIC_NAMING_URL: str = ""
    SEMANTIC_NAMING_TOKEN: str = ""
    SEMANTIC_NAMING_TIMEOUT_SECONDS: float = 30.0

    @property
    def is_development(self) -> bool:
        return self.ENV == "development"

    @property
    def cookie_secure(self) -> bool:
        if self.SESSION_COOKIE_SECURE is None:
            return not self.is_development
        return self.SESSION_COOKIE_SECURE

    @classmethod
    def from_env(cls, env: TMapping[str, str] | None = None) -> "Config":
        env = os.environ if env is None else env
        c = cls()
        c.ENV = env.get("SQLANON_ENV", c.ENV).strip().lower()
        c.SECRET_KEY = env.get("SECRET_KEY", "")
        c.MAX_CONTENT_LENGTH = _int(env, "MAX_CONTENT_LENGTH", c.MAX_CONTENT_LENGTH)
        c.SESSION_TTL_HOURS = _float(env, "SESSION_TTL_HOURS", c.SESSION_TTL_HOURS)
        if env.get("SESSION_COOKIE_SECURE", "").strip():
            c.SESSION_COOKIE_SECURE = _bool(env.get("SESSION_COOKIE_SECURE"), True)
        if env.get("ALLOWLIST", "").strip():
            c.ALLOWLIST = tuple(a.strip() for a in env["ALLOWLIST"].split(",") if a.strip())
        c.ANONYMIZE_NUMBERS = _bool(env.get("ANONYMIZE_NUMBERS"), c.ANONYMIZE_NUMBERS)
        c.ANONYMIZE_ALIASES = _bool(env.get("ANONYMIZE_ALIASES"), c.ANONYMIZE_ALIASES)
        c.ENABLE_SQLGLOT_CHECK = _bool(env.get("ENABLE_SQLGLOT_CHECK"), HAVE_SQLGLOT) and HAVE_SQLGLOT
        c.SQLGLOT_MAX_CHARS = _int(env, "SQLGLOT_MAX_CHARS", c.SQLGLOT_MAX_CHARS)
        c.DATABASE_URL = env.get("DATABASE_URL", "").strip()
        c.DATA_ENCRYPTION_KEY = env.get("DATA_ENCRYPTION_KEY", "").strip()
        c.STORE_MAPPINGS = _bool(env.get("STORE_MAPPINGS"), c.STORE_MAPPINGS)
        c.JOB_RETENTION_DAYS = _int(env, "JOB_RETENTION_DAYS", c.JOB_RETENTION_DAYS)
        c.LOGIN_MAX_FAILURES = _int(env, "LOGIN_MAX_FAILURES", c.LOGIN_MAX_FAILURES)
        c.LOGIN_LOCK_MINUTES = _int(env, "LOGIN_LOCK_MINUTES", c.LOGIN_LOCK_MINUTES)
        c.SEMANTIC_NAMING_ENABLED = _bool(env.get("SEMANTIC_NAMING_ENABLED"), False)
        c.SEMANTIC_NAMING_URL = env.get("SEMANTIC_NAMING_URL", "").strip()
        c.SEMANTIC_NAMING_TOKEN = env.get("SEMANTIC_NAMING_TOKEN", "").strip()
        c.SEMANTIC_NAMING_TIMEOUT_SECONDS = _float(env, "SEMANTIC_NAMING_TIMEOUT_SECONDS", c.SEMANTIC_NAMING_TIMEOUT_SECONDS)
        c.validate()
        return c

    def validate(self) -> None:
        if self.ENV not in ("production", "development"):
            raise ConfigError('SQLANON_ENV must be "production" or "development".')
        if self.MAX_CONTENT_LENGTH <= 0:
            raise ConfigError("MAX_CONTENT_LENGTH must be a positive number of bytes.")
        if not self.SECRET_KEY:
            if not self.is_development:
                raise ConfigError(
                    "SECRET_KEY is not set. Refusing to start in production mode. Set the "
                    "SECRET_KEY environment variable (e.g. python -c \"import secrets; "
                    "print(secrets.token_hex(32))\") or use SQLANON_ENV=development locally."
                )
            self.SECRET_KEY = secrets.token_hex(32)  # dev only: sessions reset on restart
        elif not self.is_development and len(self.SECRET_KEY) < MIN_SECRET_KEY_LENGTH:
            raise ConfigError(
                f"SECRET_KEY is too short ({len(self.SECRET_KEY)} characters; at least "
                f"{MIN_SECRET_KEY_LENGTH} are required in production). Generate one with: "
                "python -c \"import secrets; print(secrets.token_hex(32))\""
            )
        if self.SEMANTIC_NAMING_ENABLED:
            from urllib.parse import urlparse

            url = urlparse(self.SEMANTIC_NAMING_URL)
            if url.scheme not in ("https", "http") or not url.hostname:
                raise ConfigError("SEMANTIC_NAMING_ENABLED is true but SEMANTIC_NAMING_URL is not a valid URL.")
            if url.scheme != "https" and not self.is_development:
                # identifier names travel to this service: never in clear on the network
                raise ConfigError("SEMANTIC_NAMING_URL must use https in production.")
            if not 1 <= self.SEMANTIC_NAMING_TIMEOUT_SECONDS <= 300:
                raise ConfigError("SEMANTIC_NAMING_TIMEOUT_SECONDS must be between 1 and 300.")
        if self.LOGIN_MAX_FAILURES < 1 or self.LOGIN_LOCK_MINUTES < 1:
            raise ConfigError("LOGIN_MAX_FAILURES and LOGIN_LOCK_MINUTES must be at least 1.")
        if self.JOB_RETENTION_DAYS < 1:
            raise ConfigError("JOB_RETENTION_DAYS must be at least 1.")
        if not self.DATABASE_URL:
            if not self.is_development:
                raise ConfigError(
                    "DATABASE_URL is not set. Refusing to start in production mode. Example: "
                    "postgresql+psycopg://USER:PASSWORD@db:5432/sqlanon"
                )
            self.DATABASE_URL = "sqlite+pysqlite:///./sqlanon-dev.sqlite3"
        # Always required: job details (titles, references, targets, notes) are stored encrypted.
        # STORE_MAPPINGS only decides whether mappings and anonymized SQL are stored too.
        from .crypto import CryptoError, validate_keys

        if not self.DATA_ENCRYPTION_KEY:
            if not self.is_development:
                raise ConfigError(
                    "DATA_ENCRYPTION_KEY is not set. Refusing to start in production mode. Generate "
                    "a key with: openssl rand -base64 32 | tr '+/' '-_'"
                )
            from cryptography.fernet import Fernet

            # dev only: stored content becomes unreadable after a restart
            self.DATA_ENCRYPTION_KEY = Fernet.generate_key().decode()
        try:
            validate_keys(self.DATA_ENCRYPTION_KEY)
        except CryptoError as exc:
            raise ConfigError(str(exc)) from None
