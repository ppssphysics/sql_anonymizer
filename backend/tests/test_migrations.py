"""Alembic migrations: upgrade/downgrade from zero, and the models match the migrations."""

from __future__ import annotations

import os
import uuid
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config as AlembicConfig
from sqlalchemy import create_engine, inspect, text

BACKEND = Path(__file__).resolve().parents[1]


def alembic_cfg(url: str, monkeypatch) -> AlembicConfig:
    monkeypatch.setenv("DATABASE_URL", url)
    monkeypatch.chdir(BACKEND)
    return AlembicConfig(str(BACKEND / "alembic.ini"))


def tables(url: str) -> set[str]:
    eng = create_engine(url)
    try:
        return set(inspect(eng).get_table_names()) - {"alembic_version"}
    finally:
        eng.dispose()


def check_cycle(url: str, monkeypatch) -> None:
    cfg = alembic_cfg(url, monkeypatch)
    command.upgrade(cfg, "head")
    assert tables(url) == {"users", "jobs", "audit_events"}
    command.check(cfg)  # raises if the models differ from the migrations
    command.downgrade(cfg, "base")
    assert tables(url) == set()
    command.upgrade(cfg, "head")
    assert tables(url) == {"users", "jobs", "audit_events"}


def test_migrations_up_down_up_on_sqlite(tmp_path, monkeypatch):
    check_cycle(f"sqlite+pysqlite:///{tmp_path / 'm.sqlite3'}", monkeypatch)


@pytest.fixture()
def pg_url(monkeypatch):
    """A fresh, empty schema on the PostgreSQL server named by TEST_DATABASE_URL."""
    base = os.environ["TEST_DATABASE_URL"]
    schema = f"t_{uuid.uuid4().hex[:12]}"
    admin = create_engine(base)
    with admin.begin() as conn:
        conn.execute(text(f'CREATE SCHEMA "{schema}"'))
    sep = "&" if "?" in base else "?"
    yield f"{base}{sep}options=-csearch_path%3D{schema}"
    with admin.begin() as conn:
        conn.execute(text(f'DROP SCHEMA "{schema}" CASCADE'))
    admin.dispose()


@pytest.mark.pg
def test_migrations_up_down_up_on_postgresql(pg_url, monkeypatch):
    check_cycle(pg_url, monkeypatch)


@pytest.mark.pg
def test_audit_events_are_append_only_on_postgresql(pg_url, monkeypatch):
    command.upgrade(alembic_cfg(pg_url, monkeypatch), "head")
    eng = create_engine(pg_url)
    with eng.begin() as conn:
        conn.execute(text(
            "INSERT INTO audit_events (ts, action, outcome, details) "
            "VALUES (now(), 'login_failed', 'denied', '{}')"
        ))
    for stmt in ("UPDATE audit_events SET outcome = 'ok'", "DELETE FROM audit_events",
                 "TRUNCATE audit_events"):
        with pytest.raises(Exception, match="append-only"):
            with eng.begin() as conn:
                conn.execute(text(stmt))
    with eng.connect() as conn:
        assert conn.execute(text("SELECT count(*), min(outcome) FROM audit_events")).one() == (1, "denied")
    eng.dispose()
