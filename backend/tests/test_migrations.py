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
    assert tables(url) == {"users", "jobs", "audit_events", "work_items"}
    command.check(cfg)  # raises if the models differ from the migrations
    command.downgrade(cfg, "base")
    assert tables(url) == set()
    command.upgrade(cfg, "head")
    assert tables(url) == {"users", "jobs", "audit_events", "work_items"}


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


def test_existing_runs_are_grouped_into_untitled_work_items(tmp_path, monkeypatch):
    url = f"sqlite+pysqlite:///{tmp_path / 'g.sqlite3'}"
    cfg = alembic_cfg(url, monkeypatch)
    command.upgrade(cfg, "0001")
    eng = create_engine(url)
    u, a1, r1, r2, x = (uuid.uuid4().hex for _ in range(5))
    with eng.begin() as conn:
        conn.execute(text("INSERT INTO users (id, username, password_hash, role, is_active, must_change_password, "
                          "failed_logins, created_at) VALUES (:u, 'old', 'h', 'user', 1, 0, 0, '2026-01-01')"), {"u": u})
        for run, kind, parent, day in ((a1, "anonymize", None, "02"), (r1, "restore", a1, "03"),
                                       (x, "anonymize", a1, "04"), (r2, "restore", None, "05")):
            conn.execute(text(
                "INSERT INTO jobs (id, user_id, kind, parent_job_id, created_at, expires_at, source_sha256, "
                "original_chars, stripped_chars, output_chars, placeholder_counts, options, leak_ok) VALUES "
                "(:id, :u, :k, :p, :c, :e, 'h', 1, 1, 1, '{}', '{}', 1)"),
                {"id": run, "u": u, "k": kind, "p": parent, "c": f"2026-01-{day} 00:00:00", "e": f"2026-02-{day} 00:00:00"})
    command.upgrade(cfg, "head")
    with eng.connect() as conn:
        items = {r[0]: r[1] for r in conn.execute(text("SELECT id, work_item_id FROM jobs"))}
        assert items[a1] == items[r1] == items[x]  # the anonymize run, its restore and its extension
        assert items[r2] != items[a1]  # a restore from an uploaded mapping stands alone
        rows = conn.execute(text("SELECT purpose, title_enc, expires_at FROM work_items ORDER BY created_at")).all()
        assert [r[0] for r in rows] == ["other", "other"] and rows[0][1] is None
        assert str(rows[0][2]).startswith("2026-02-04")  # the latest expiry of its runs
    eng.dispose()
