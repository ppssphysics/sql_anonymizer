"""Passwords, login and lockout.

Login answers identically (same status, same message, same work: one Argon2 verification)
for an unknown user, a wrong password, a disabled account and a locked account, so the
response does not reveal which usernames exist.
"""

from __future__ import annotations

import re
import secrets
import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError, VerifyMismatchError
from sqlalchemy.orm import Session

from .db import User
from .repositories import UserRepository

MIN_PASSWORD_LENGTH = 12
MAX_PASSWORD_LENGTH = 1024  # Argon2 accepts more; this only bounds the work per request
USERNAME_RE = re.compile(r"^[a-z0-9][a-z0-9._-]{1,63}$")
LOGIN_FAILED_MESSAGE = "Invalid username or password, or the account is temporarily locked."

_hasher = PasswordHasher()  # Argon2id with the library's current recommended parameters
# Verified when the username is unknown, so that case costs the same time as a real check.
_DUMMY_HASH = _hasher.hash(secrets.token_urlsafe(16))


class PasswordPolicyError(ValueError):
    pass


def normalize_username(username: str) -> str:
    return username.strip().lower()


def validate_username(username: str) -> str:
    name = normalize_username(username)
    if not USERNAME_RE.match(name):
        raise ValueError(
            "Usernames are 2-64 characters: lower-case letters, digits, '.', '_' or '-', "
            "starting with a letter or digit."
        )
    return name


def check_password_policy(password: str) -> None:
    if len(password) < MIN_PASSWORD_LENGTH:
        raise PasswordPolicyError(f"The password must be at least {MIN_PASSWORD_LENGTH} characters long.")
    if len(password) > MAX_PASSWORD_LENGTH:
        raise PasswordPolicyError(f"The password must be at most {MAX_PASSWORD_LENGTH} characters long.")


def hash_password(password: str) -> str:
    return _hasher.hash(password)


def verify_password(password_hash: str, password: str) -> bool:
    try:
        return _hasher.verify(password_hash, password)
    except (VerifyMismatchError, VerificationError, InvalidHashError):
        return False


def generate_temporary_password() -> str:
    return secrets.token_urlsafe(15)  # 20 characters


@dataclass
class LoginResult:
    user: User | None  # None means: refused (same answer whatever the reason)
    # For the audit trail only: the existing account a failed attempt targeted, if any.
    known_user_id: "uuid.UUID | None" = None


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _aware(dt: datetime | None) -> datetime | None:
    # SQLite returns naive datetimes even for timezone=True columns
    if dt is not None and dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt


def attempt_login(
    db: Session, username: str, password: str, *, max_failures: int, lock_minutes: int
) -> LoginResult:
    if len(password) > MAX_PASSWORD_LENGTH:
        password = password[:MAX_PASSWORD_LENGTH]
    user = UserRepository(db).get_by_username(normalize_username(username))
    if user is None:
        verify_password(_DUMMY_HASH, password)
        return LoginResult(None)
    now = _now()
    ok = verify_password(user.password_hash, password)  # always verify: constant work
    locked_until = _aware(user.locked_until)
    if not user.is_active or (locked_until is not None and locked_until > now):
        return LoginResult(None, user.id)
    if not ok:
        user.failed_logins += 1
        if user.failed_logins >= max_failures:
            user.locked_until = now + timedelta(minutes=lock_minutes)
            user.failed_logins = 0
        return LoginResult(None, user.id)
    user.failed_logins = 0
    user.locked_until = None
    user.last_login_at = now
    if _hasher.check_needs_rehash(user.password_hash):
        user.password_hash = hash_password(password)
    return LoginResult(user)
