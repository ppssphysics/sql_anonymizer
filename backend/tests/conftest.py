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
