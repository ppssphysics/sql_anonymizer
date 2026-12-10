import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

FIXTURES = ROOT / "tests" / "fixtures"
SQL_FIXTURES = sorted(FIXTURES.glob("*.sql"))


def load(name: str) -> str:
    from sqlanon import decode_sql_bytes

    return decode_sql_bytes((FIXTURES / name).read_bytes()).text


@pytest.fixture(params=SQL_FIXTURES, ids=lambda p: p.name)
def fixture_sql(request) -> str:
    from sqlanon import decode_sql_bytes

    return decode_sql_bytes(request.param.read_bytes()).text


def make_test_app(**cfg):
    """An app on a fresh in-memory SQLite database (schema created directly: tests only)."""
    from cryptography.fernet import Fernet

    from app.config import Config
    from app.db import Base, make_engine
    from app.main import create_app

    cfg.setdefault("SECRET_KEY", "test-key")
    cfg.setdefault("DATABASE_URL", "sqlite+pysqlite:///:memory:")
    cfg.setdefault("DATA_ENCRYPTION_KEY", Fernet.generate_key().decode())
    config = Config(**cfg)
    config.validate()
    engine = make_engine(config.DATABASE_URL)
    Base.metadata.create_all(engine)
    return create_app(config, engine=engine)


def pytest_collection_modifyitems(config, items):
    import os

    if os.environ.get("TEST_DATABASE_URL"):
        return
    skip = pytest.mark.skip(reason="set TEST_DATABASE_URL to a PostgreSQL database to run")
    for item in items:
        if "pg" in item.keywords:
            item.add_marker(skip)


@pytest.fixture(autouse=True)
def _fast_password_hashing(monkeypatch):
    """Production Argon2 parameters cost 64 MB and tens of ms per hash: use cheap ones in tests."""
    from argon2 import PasswordHasher

    import app.auth as auth

    fast = PasswordHasher(time_cost=1, memory_cost=8, parallelism=1)
    monkeypatch.setattr(auth, "_hasher", fast)
    monkeypatch.setattr(auth, "_DUMMY_HASH", fast.hash("dummy"))


TEST_PASSWORD = "correct horse battery staple"


def add_user(app, username="alice", *, role="user", password=TEST_PASSWORD, must_change=False, active=True):
    from app.auth import hash_password
    from app.repositories import UserRepository

    with app.state.session_factory() as db:
        user = UserRepository(db).create(username, hash_password(password), role=role,
                                         must_change_password=must_change)
        user.is_active = active
        db.commit()
        return user.id


def login(client, username="alice", password=TEST_PASSWORD):
    token = client.get("/api/session").json()["csrf_token"]
    return client.post("/api/login", json={"username": username, "password": password},
                       headers={"X-CSRF-Token": token})


def logged_in_client(app=None, username="alice", role="user", **cfg):
    """A TestClient for `app` (a new one if None) logged in as a new user."""
    from fastapi.testclient import TestClient

    app = app if app is not None else make_test_app(**cfg)
    add_user(app, username, role=role)
    client = TestClient(app, base_url="https://testserver")
    r = login(client, username)
    assert r.status_code == 200, r.text
    return client
