"""Database access. Routers never query the database directly; they go through these classes.

Repositories never commit: the per-request session (db.get_db) commits once, before the
response is sent.
"""

from __future__ import annotations

import uuid

from sqlalchemy import select
from sqlalchemy.orm import Session

from .db import User


class UserRepository:
    def __init__(self, db: Session) -> None:
        self.db = db

    def get(self, user_id: uuid.UUID) -> User | None:
        return self.db.get(User, user_id)

    def get_by_username(self, username: str) -> User | None:
        return self.db.scalar(select(User).where(User.username == username))

    def create(self, username: str, password_hash: str, *, role: str = "user",
               must_change_password: bool = True) -> User:
        user = User(username=username, password_hash=password_hash, role=role,
                    must_change_password=must_change_password)
        self.db.add(user)
        self.db.flush()
        return user
