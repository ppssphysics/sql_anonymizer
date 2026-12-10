"""Audit trail: who did what, when, with which outcome.

HARD RULE: ``details`` never contains SQL, identifiers, literals, mapping entries, usernames
typed at login, file names or passwords. Only numbers, booleans, None, dicts of numbers, and
strings under a few known keys whose values the code itself chooses (error codes, encodings,
sources). ``safe_details`` enforces this: anything else raises ValueError, so a careless new
call site fails in tests instead of leaking.

Successful actions are recorded in the request's transaction (atomic with the job they
describe). Failures are recorded in their own transaction, because the request's transaction is
rolled back.
"""

from __future__ import annotations

import re
import uuid
from typing import Any

from fastapi import Request
from sqlalchemy.orm import Session, sessionmaker

from .db import AuditEvent

ACTIONS = (
    "login", "login_failed", "logout", "password_changed",
    "anonymize", "anonymize_rejected", "leak_blocked", "deanonymize",
    "download_anonymized", "download_mapping", "download_restored", "mapping_uploaded",
    "job_expired", "user_created", "user_disabled", "user_enabled", "password_reset", "role_changed",
    "job_created", "job_updated", "job_deleted",
)
OUTCOMES = ("ok", "denied", "error")

# String values are accepted only under these keys, and only if they look like a code.
# "admin" holds the username of the administrator who acted (an existing account name).
_STRING_KEYS = frozenset({"error_code", "encoding", "source", "mapping_source", "role", "by", "purpose", "admin", "work_item"})
_CODE_RE = re.compile(r"^[A-Za-z0-9_.()\- ]{0,40}$")


def safe_details(details: dict[str, Any]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for key, value in details.items():
        if not re.fullmatch(r"[a-z_]{1,40}", key):
            raise ValueError(f"audit detail key not allowed: {key!r}")
        if value is None or isinstance(value, (bool, int, float)):
            out[key] = value
        elif isinstance(value, dict) and all(
            isinstance(k, str) and re.fullmatch(r"[a-z_]{1,20}", k) and isinstance(v, int)
            for k, v in value.items()
        ):
            out[key] = dict(value)
        elif isinstance(value, str) and key in _STRING_KEYS and _CODE_RE.match(value):
            out[key] = value
        else:
            raise ValueError(f"audit detail {key!r} has a value type that is not allowed")
    return out


def client_ip(request: Request | None) -> str | None:
    if request is None or request.client is None:
        return None
    return request.client.host[:64]


def make_event(action: str, outcome: str, *, user_id: uuid.UUID | None, job_id: uuid.UUID | None,
               ip: str | None, details: dict[str, Any]) -> AuditEvent:
    if action not in ACTIONS:
        raise ValueError(f"unknown audit action {action!r}")
    if outcome not in OUTCOMES:
        raise ValueError(f"unknown audit outcome {outcome!r}")
    return AuditEvent(action=action, outcome=outcome, user_id=user_id, job_id=job_id, ip=ip,
                      details=safe_details(details))


class AuditLog:
    """Records events in a given session (same transaction as the action)."""

    def __init__(self, db: Session, request: Request | None = None) -> None:
        self.db = db
        self.ip = client_ip(request)

    def record(self, action: str, outcome: str = "ok", *, user_id: uuid.UUID | None = None,
               job_id: uuid.UUID | None = None, **details: Any) -> None:
        self.db.add(make_event(action, outcome, user_id=user_id, job_id=job_id, ip=self.ip, details=details))


def record_now(factory: sessionmaker[Session], request: Request | None, action: str, outcome: str, *,
               user_id: uuid.UUID | None = None, job_id: uuid.UUID | None = None, **details: Any) -> None:
    """Record in its own transaction (for failures, whose request transaction is rolled back)."""
    with factory() as db:
        db.add(make_event(action, outcome, user_id=user_id, job_id=job_id, ip=client_ip(request), details=details))
        db.commit()
