"""Settings, overridable by environment variables (see README)."""

from __future__ import annotations

import os
import secrets
from dataclasses import dataclass, field
from typing import Mapping as TMapping

from sqlanon.keywords import DEFAULT_ALLOWLIST
from sqlanon.sanity import HAVE_SQLGLOT


class ConfigError(RuntimeError):
    pass


def _bool(v: str | None, default: bool) -> bool:
    if v is None or v.strip() == "":
        return default
    return v.strip().lower() in ("1", "true", "yes", "on")


@dataclass
class Config:
    SECRET_KEY: str = ""
    ENV: str = "production"  # "production" or "development"
    HOST: str = "127.0.0.1"
    PORT: int = 8080
    THREADS: int = 8
    MAX_CONTENT_LENGTH: int = 10 * 1024 * 1024
    SESSION_TTL_HOURS: float = 8.0
    MAX_JOBS_PER_SESSION: int = 20
    ALLOWLIST: tuple[str, ...] = field(default_factory=lambda: tuple(DEFAULT_ALLOWLIST))
    ANONYMIZE_NUMBERS: bool = False
    ANONYMIZE_ALIASES: bool = True
    ENABLE_SQLGLOT_CHECK: bool = HAVE_SQLGLOT

    @classmethod
    def from_env(cls, env: TMapping[str, str] | None = None) -> "Config":
        env = os.environ if env is None else env
        c = cls()
        c.ENV = env.get("SQLANON_ENV", c.ENV).strip().lower()
        c.SECRET_KEY = env.get("SECRET_KEY", "")
        c.HOST = env.get("HOST", c.HOST)
        c.PORT = int(env.get("PORT", c.PORT))
        c.THREADS = int(env.get("THREADS", c.THREADS))
        c.MAX_CONTENT_LENGTH = int(env.get("MAX_CONTENT_LENGTH", c.MAX_CONTENT_LENGTH))
        c.SESSION_TTL_HOURS = float(env.get("SESSION_TTL_HOURS", c.SESSION_TTL_HOURS))
        c.MAX_JOBS_PER_SESSION = int(env.get("MAX_JOBS_PER_SESSION", c.MAX_JOBS_PER_SESSION))
        if env.get("ALLOWLIST"):
            c.ALLOWLIST = tuple(a.strip() for a in env["ALLOWLIST"].split(",") if a.strip())
        c.ANONYMIZE_NUMBERS = _bool(env.get("ANONYMIZE_NUMBERS"), c.ANONYMIZE_NUMBERS)
        c.ANONYMIZE_ALIASES = _bool(env.get("ANONYMIZE_ALIASES"), c.ANONYMIZE_ALIASES)
        c.ENABLE_SQLGLOT_CHECK = _bool(env.get("ENABLE_SQLGLOT_CHECK"), HAVE_SQLGLOT) and HAVE_SQLGLOT
        c.validate()
        return c

    def validate(self) -> None:
        if self.ENV not in ("production", "development"):
            raise ConfigError('SQLANON_ENV must be "production" or "development".')
        if not self.SECRET_KEY:
            if self.ENV == "production":
                raise ConfigError(
                    "SECRET_KEY is not set. Refusing to start in production mode. Set the "
                    "SECRET_KEY environment variable (e.g. python -c \"import secrets; "
                    "print(secrets.token_hex(32))\") or use SQLANON_ENV=development locally."
                )
            self.SECRET_KEY = secrets.token_hex(32)  # dev only: sessions reset on restart
