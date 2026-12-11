"""Jobs in the database: persistence, ownership, encryption at rest, expiry, metadata-only mode."""

from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone

import pytest
from conftest import add_user, login, make_test_app
from cryptography.fernet import Fernet
from fastapi.testclient import TestClient
from sqlalchemy import text

from app.config import Config
from app.db import Base, Job, make_engine
from app.main import create_app
from app.purge import purge_expired

SQL = "SELECT c.CustomerName FROM dbo.Customers c WHERE c.Region = N'Zürich-Nord'"
SECRETS = ("CustomerName", "Customers", "Zürich-Nord", "Zürich")
AI_ANSWER = "SELECT x.col_0001 FROM dbo.obj_0001 AS x WHERE x.col_0002 = N'str_0001'"
RESTORED = "SELECT x.CustomerName FROM dbo.Customers AS x WHERE x.Region = N'Zürich-Nord'"


def client_for(app, username: str) -> TestClient:
    c = TestClient(app, base_url="https://testserver")
    assert login(c, username).status_code == 200
    return c


def csrf(c: TestClient) -> dict[str, str]:
    return {"X-CSRF-Token": c.get("/api/session").json()["csrf_token"]}


def anonymize(c: TestClient, sql: str = SQL, **fields) -> dict:
    r = c.post("/api/anonymize", data={"sql": sql, **fields}, headers=csrf(c))
    assert r.status_code == 200, r.text
    return r.json()


def restore(c: TestClient, sql: str, **fields):
    return c.post("/api/deanonymize", data={"sql": sql, **fields}, headers=csrf(c))


def raw_rows(app) -> list[dict]:
    with app.state.engine.connect() as conn:
        return [dict(r._mapping) for r in conn.execute(text("SELECT * FROM jobs"))]


def all_stored_bytes(app) -> bytes:
    """Every value of every row of every table, as bytes: what a database dump would reveal."""
    out = []
    with app.state.engine.connect() as conn:
        for table in ("users", "jobs", "audit_events"):
            for row in conn.execute(text(f"SELECT * FROM {table}")):
                for v in row:
                    out.append(v if isinstance(v, bytes) else str(v).encode())
    return b"\n".join(out)


@pytest.fixture()
def file_db(tmp_path):
    url = f"sqlite+pysqlite:///{tmp_path / 'jobs.sqlite3'}"
    Base.metadata.create_all(make_engine(url))
    return url


def app_on(url: str, key: str, **cfg):
    config = Config(SECRET_KEY="restart-proof-secret-" + "x" * 20, DATABASE_URL=url, DATA_ENCRYPTION_KEY=key, **cfg)
    return create_app(config, engine=make_engine(url))


# ------------------------------------------------------------------ persistence
def test_a_job_survives_a_restart_and_another_browser(file_db):
    key = Fernet.generate_key().decode()
    first = app_on(file_db, key)
    add_user(first, "alice")
    job_id = anonymize(client_for(first, "alice"))["job_id"]

    # "restart": a new process (empty memory) on the same database and key, another browser
    second = app_on(file_db, key)
    c = client_for(second, "alice")
    listing = c.get("/api/jobs?kind=anonymize").json()["items"]
    assert [j["job_id"] for j in listing] == [job_id]
    assert listing[0]["label"] == SQL[:70] + "…" and listing[0]["has_mapping"] is True
    r = restore(c, AI_ANSWER, mapping_job=job_id)
    assert r.status_code == 200 and r.json()["restored_sql"] == RESTORED
    assert c.get(f"/api/jobs/{job_id}/anonymized.sql").status_code == 200
    assert c.get(f"/api/jobs/{job_id}/mapping.json").json()["job_id"] == job_id


def test_restore_jobs_are_listed_with_counts_only(file_db):
    app = app_on(file_db, Fernet.generate_key().decode())
    add_user(app, "alice")
    c = client_for(app, "alice")
    job_id = anonymize(c)["job_id"]
    rid = restore(c, AI_ANSWER + " -- note col_009", mapping_job=job_id).json()["job_id"]
    item = c.get("/api/jobs?kind=restore").json()["items"][0]
    assert item["job_id"] == rid and item["parent_job_id"] == job_id
    # col_009 in the AI comment is a mangled placeholder: reported like one in code (issue #2)
    assert item["report_counts"]["ai_comments"] == 1 and item["report_counts"]["near_misses"] == 1
    assert item["has_restored_sql"] is True and item["has_mapping"] is False
    assert c.get(f"/api/jobs/{rid}/restored.sql").content.decode() == RESTORED + " -- note col_009"


def test_extending_a_mapping_creates_a_new_job_linked_to_its_parent():
    app = make_test_app()
    add_user(app, "alice")
    c = client_for(app, "alice")
    parent = anonymize(c)["job_id"]
    child = anonymize(c, "SELECT Email FROM dbo.Customers", extend_job=parent)
    assert child["job_id"] != parent
    assert child["anonymized_sql"] == "SELECT col_0003 FROM dbo.obj_0001"
    items = {j["job_id"]: j for j in c.get("/api/jobs?kind=anonymize").json()["items"]}
    assert items[child["job_id"]]["parent_job_id"] == parent
    mapping = c.get(f"/api/jobs/{child['job_id']}/mapping.json").json()
    assert mapping["job_id"] == child["job_id"]  # the downloaded JSON carries the new id
    assert {e["original"] for e in mapping["entries"]} >= {"Customers", "Email"}


# ------------------------------------------------------------------ ownership
def test_users_cannot_see_each_others_jobs():
    app = make_test_app()
    add_user(app, "alice")
    add_user(app, "bob")
    alice, bob = client_for(app, "alice"), client_for(app, "bob")
    job_id = anonymize(alice)["job_id"]
    rid = restore(alice, AI_ANSWER, mapping_job=job_id).json()["job_id"]

    assert bob.get("/api/jobs").json()["items"] == []
    for path in (f"/api/jobs/{job_id}/anonymized.sql", f"/api/jobs/{job_id}/mapping.json",
                 f"/api/jobs/{rid}/restored.sql"):
        r = bob.get(path)
        assert r.status_code == 404 and r.json()["error"]["code"] == "not_found", path
    for field in ("mapping_job", "extend_job"):
        endpoint = "/api/deanonymize" if field == "mapping_job" else "/api/anonymize"
        r = bob.post(endpoint, data={"sql": AI_ANSWER, field: job_id}, headers=csrf(bob))
        assert r.status_code == 404, field
    assert len(alice.get("/api/jobs").json()["items"]) == 2


def test_job_list_is_paginated():
    import app.routers.jobs as jobs_router

    app = make_test_app()
    add_user(app, "alice")
    c = client_for(app, "alice")
    for i in range(5):
        anonymize(c, f"SELECT a FROM t{i}")
    old = jobs_router.PAGE_SIZE
    jobs_router.PAGE_SIZE = 2
    try:
        p1, p3 = c.get("/api/jobs?page=1").json(), c.get("/api/jobs?page=3").json()
    finally:
        jobs_router.PAGE_SIZE = old
    assert p1["pages"] == 3 and len(p1["items"]) == 2 and len(p3["items"]) == 1
    assert p1["items"][0]["label"] == "SELECT a FROM t4"  # newest first


# ------------------------------------------------------------------ encryption at rest
def test_stored_content_is_encrypted_and_restored_sql_is_never_stored():
    app = make_test_app()
    add_user(app, "alice")
    c = client_for(app, "alice")
    job_id = anonymize(c, extra_allowlist="SecretAllowlistedName")["job_id"]
    restore(c, AI_ANSWER, mapping_job=job_id)

    dump = all_stored_bytes(app)
    for secret in SECRETS + ("SecretAllowlistedName",):
        assert secret.encode() not in dump, secret
    assert b"col_0001" not in dump and b"obj_0001" not in dump  # nor the anonymized SQL
    rows = {r["kind"]: r for r in raw_rows(app)}
    assert rows["anonymize"]["mapping_enc"] and rows["anonymize"]["anonymized_sql_enc"] and rows["anonymize"]["label_enc"]
    assert rows["restore"]["mapping_enc"] is None and rows["restore"]["anonymized_sql_enc"] is None
    assert rows["restore"]["label_enc"] is None
    assert rows["anonymize"]["options"] in ({"anonymize_numbers": False, "anonymize_aliases": True,
                                             "extra_allowlist_entries": 1},
                                            '{"anonymize_numbers": false, "anonymize_aliases": true, "extra_allowlist_entries": 1}')


def test_leak_blocked_output_is_not_stored(monkeypatch):
    import app.routers.anonymize as route_module
    from sqlanon.leakcheck import LeakFinding, LeakReport

    real = route_module.anonymize

    def leaky(*args, **kwargs):
        res = real(*args, **kwargs)
        res.leak_report = LeakReport(ok=False, findings=[LeakFinding(1, 8, "col_0001", "CustomerName", "exact")])
        return res

    monkeypatch.setattr(route_module, "anonymize", leaky)
    app = make_test_app()
    add_user(app, "alice")
    c = client_for(app, "alice")
    job_id = anonymize(c)["job_id"]
    row = raw_rows(app)[0]
    assert row["leak_ok"] in (False, 0) and row["anonymized_sql_enc"] is None
    assert c.get(f"/api/jobs/{job_id}/anonymized.sql").status_code == 403
    assert c.get("/api/jobs").json()["items"][0]["has_anonymized_sql"] is False


def test_undecryptable_content_gives_a_friendly_error(file_db):
    first = app_on(file_db, Fernet.generate_key().decode())
    add_user(first, "alice")
    job_id = anonymize(client_for(first, "alice"))["job_id"]

    other_key = app_on(file_db, Fernet.generate_key().decode())  # the key was lost or changed
    c = client_for(other_key, "alice")
    r = restore(c, AI_ANSWER, mapping_job=job_id)
    assert r.status_code == 400
    assert r.json()["error"] == {
        "code": "job_unreadable",
        "message": "This job can no longer be read (the encryption key changed). Upload the mapping JSON instead.",
    }
    assert c.get(f"/api/jobs/{job_id}/mapping.json").status_code == 400
    assert c.get("/api/jobs").json()["items"][0]["label"] == "(label not stored)"


# ------------------------------------------------------------------ expiry
def test_expiry_deletes_content_but_keeps_the_row():
    app = make_test_app()
    add_user(app, "alice")
    c = client_for(app, "alice")
    job_id = anonymize(c)["job_id"]
    with app.state.session_factory() as db:
        db.get(Job, uuid.UUID(job_id)).expires_at = datetime.now(timezone.utc) - timedelta(minutes=1)
        db.commit()

    # before the purge runs, expired content is already refused
    r = c.get(f"/api/jobs/{job_id}/mapping.json")
    assert r.status_code == 410 and r.json()["error"]["code"] == "job_expired"
    assert purge_expired(app.state.session_factory) == [uuid.UUID(job_id)]
    assert purge_expired(app.state.session_factory) == []  # idempotent
    row = raw_rows(app)[0]
    assert row["mapping_enc"] is None and row["anonymized_sql_enc"] is None and row["label_enc"] is None
    assert row["source_sha256"] and row["original_chars"] == len(SQL)  # metadata kept
    item = c.get("/api/jobs").json()["items"][0]
    assert item["has_mapping"] is False and item["label"] == "(label not stored)"
    assert restore(c, AI_ANSWER, mapping_job=job_id).status_code == 410


def test_unexpired_jobs_are_not_purged():
    app = make_test_app()
    add_user(app, "alice")
    anonymize(client_for(app, "alice"))
    assert purge_expired(app.state.session_factory) == []
    assert raw_rows(app)[0]["mapping_enc"] is not None


def test_purge_cli(file_db, monkeypatch, capsys):
    from app.cli import main as cli

    app = app_on(file_db, Fernet.generate_key().decode(), JOB_RETENTION_DAYS=1)
    add_user(app, "alice")
    anonymize(client_for(app, "alice"))
    with app.state.engine.begin() as conn:
        conn.execute(text("UPDATE jobs SET expires_at = '2000-01-01 00:00:00'"))
    monkeypatch.setenv("DATABASE_URL", file_db)
    assert cli(["purge-expired"]) == 0
    assert "Purged the content of 1 expired job(s)." in capsys.readouterr().out


# ------------------------------------------------------------------ metadata-only mode
KEY = Fernet.generate_key().decode()


def test_store_mappings_false_keeps_content_in_memory_only(file_db):
    app = create_app(Config(SECRET_KEY="k" * 40, DATABASE_URL=file_db, STORE_MAPPINGS=False,
                                   DATA_ENCRYPTION_KEY=KEY),
                     engine=make_engine(file_db))
    add_user(app, "alice")
    c = client_for(app, "alice")
    assert c.get("/api/config").json()["store_mappings"] is False
    job_id = anonymize(c)["job_id"]
    row = raw_rows(app)[0]
    assert row["mapping_enc"] is None and row["anonymized_sql_enc"] is None and row["label_enc"] is None
    assert SECRETS[0].encode() not in all_stored_bytes(app)
    # usable in this process...
    assert restore(c, AI_ANSWER, mapping_job=job_id).json()["restored_sql"] == RESTORED
    assert c.get("/api/jobs?kind=anonymize").json()["items"][0]["label"].startswith("SELECT c.CustomerName")
    # ...but not after a restart
    restarted = create_app(Config(SECRET_KEY="k" * 40, DATABASE_URL=file_db, STORE_MAPPINGS=False,
                                   DATA_ENCRYPTION_KEY=KEY),
                           engine=make_engine(file_db))
    c2 = client_for(restarted, "alice")
    item = c2.get("/api/jobs").json()["items"]
    assert [j["job_id"] for j in item if j["kind"] == "anonymize"] == [job_id]
    r = restore(c2, AI_ANSWER, mapping_job=job_id)
    assert r.status_code == 410 and r.json()["error"]["code"] == "job_content_gone"


def test_restored_sql_download_expires_from_memory(monkeypatch):
    import app.restore_cache as rc

    app = make_test_app()
    add_user(app, "alice")
    c = client_for(app, "alice")
    job_id = anonymize(c)["job_id"]
    rid = restore(c, AI_ANSWER, mapping_job=job_id).json()["job_id"]
    now = [rc.time.monotonic() + rc.RESTORED_TTL_SECONDS + 1]
    app.state.memory_cache._clock = lambda: now[0]
    r = c.get(f"/api/jobs/{rid}/restored.sql")
    assert r.status_code == 404 and r.json()["error"]["code"] == "restored_gone"
    assert "Run the restore again" in r.json()["error"]["message"]
