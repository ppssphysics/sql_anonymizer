"""Audit trail: one event per action, failures recorded, nothing sensitive stored, admin view."""

from __future__ import annotations

import json
import logging
import uuid
from datetime import datetime, timedelta, timezone

import pytest
from conftest import add_user, login, make_test_app
from fastapi.testclient import TestClient
from sqlalchemy import select, text

from app.audit import ACTIONS, safe_details
from app.db import AuditEvent, Job, User
from app.purge import purge_expired

# Distinctive names: if any of these shows up in the audit trail, metadata or logs, it leaked.
SQL = ("SELECT zq.QuuxSecretColumn FROM FinanceVault.dbo.ZanzibarLedger zq "
       "WHERE zq.Code = N'Ultrasecret-Ω' -- comment Kumquat")
SECRETS = ("QuuxSecretColumn", "FinanceVault", "ZanzibarLedger", "Ultrasecret", "Kumquat", "zq")


@pytest.fixture()
def app():
    a = make_test_app()
    add_user(a, "alice")
    add_user(a, "bob")
    add_user(a, "root", role="admin")
    return a


def client_for(app, name: str) -> TestClient:
    c = TestClient(app, base_url="https://testserver")
    assert login(c, name).status_code == 200
    return c


def csrf(c: TestClient) -> dict[str, str]:
    return {"X-CSRF-Token": c.get("/api/session").json()["csrf_token"]}


def events(app) -> list[AuditEvent]:
    with app.state.session_factory() as db:
        rows = db.scalars(select(AuditEvent).order_by(AuditEvent.id)).all()
        for r in rows:
            db.expunge(r)
        return list(rows)


def user_id(app, name: str) -> uuid.UUID:
    with app.state.session_factory() as db:
        return db.scalar(select(User.id).where(User.username == name))


def new_events(app, since: int) -> list[AuditEvent]:
    return [e for e in events(app) if e.id > since]


def last_id(app) -> int:
    evs = events(app)
    return evs[-1].id if evs else 0


# ------------------------------------------------------------------ one event per action
def test_login_and_logout_events(app):
    c = TestClient(app, base_url="https://testserver")
    login(c, "alice")
    login(c, "alice", "wrong password!!")
    login(c, "nobody-at-all", "whatever password")
    c2 = client_for(app, "bob")
    c2.post("/api/logout", headers=csrf(c2))
    evs = [(e.action, e.outcome, e.user_id) for e in events(app)]
    assert evs == [
        ("login", "ok", user_id(app, "alice")),
        ("login_failed", "denied", user_id(app, "alice")),  # existing account: attributed
        ("login_failed", "denied", None),  # unknown username: never recorded
        ("login", "ok", user_id(app, "bob")),
        ("logout", "ok", user_id(app, "bob")),
    ]
    assert all(e.ip == "testclient" for e in events(app))
    assert "nobody-at-all" not in json.dumps([e.details for e in events(app)])


def test_anonymize_restore_and_downloads_events(app):
    c = client_for(app, "alice")
    start = last_id(app)
    body = c.post("/api/anonymize", data={"sql": SQL}, headers=csrf(c)).json()
    job_id = uuid.UUID(body["job_id"])
    c.get(f"/api/jobs/{job_id}/anonymized.sql")
    mapping = c.get(f"/api/jobs/{job_id}/mapping.json").content
    rid = c.post("/api/deanonymize", data={"sql": body["anonymized_sql"], "mapping_job": str(job_id)},
                 headers=csrf(c)).json()["job_id"]
    c.get(f"/api/jobs/{rid}/restored.sql")
    c.post("/api/deanonymize", data={"sql": body["anonymized_sql"]},
           files={"mapping_file": ("m.json", mapping, "application/json")}, headers=csrf(c))

    evs = new_events(app, start)
    alice = user_id(app, "alice")
    assert [(e.action, e.outcome) for e in evs] == [
        ("anonymize", "ok"), ("download_anonymized", "ok"), ("download_mapping", "ok"),
        ("deanonymize", "ok"), ("download_restored", "ok"),
        ("mapping_uploaded", "ok"), ("deanonymize", "ok"),
    ]
    assert all(e.user_id == alice for e in evs)
    assert evs[0].job_id == job_id and evs[1].job_id == job_id and evs[2].job_id == job_id
    assert evs[3].job_id == uuid.UUID(rid) and evs[4].job_id == uuid.UUID(rid)
    a = evs[0].details
    assert a["source"] == "paste" and a["encoding"] == "pasted text" and a["extended"] is False
    assert a["placeholders"] == sum(a["by_prefix"].values()) and a["original_chars"] == len(SQL)
    assert evs[3].details["mapping_source"] == "job" and evs[3].details["restored"] > 0
    assert evs[5].details == {"entries": a["placeholders"], "purpose": "restore"}
    assert evs[6].details["mapping_source"] == "file"


def test_leak_blocked_is_recorded_as_denied(app, monkeypatch):
    import app.routers.anonymize as route_module
    from sqlanon.leakcheck import LeakFinding, LeakReport

    real = route_module.anonymize

    def leaky(*args, **kwargs):
        res = real(*args, **kwargs)
        res.leak_report = LeakReport(ok=False, findings=[LeakFinding(1, 8, "col_0001", "QuuxSecretColumn", "exact")])
        return res

    monkeypatch.setattr(route_module, "anonymize", leaky)
    c = client_for(app, "alice")
    start = last_id(app)
    job_id = c.post("/api/anonymize", data={"sql": SQL}, headers=csrf(c)).json()["job_id"]
    c.get(f"/api/jobs/{job_id}/anonymized.sql")
    evs = new_events(app, start)
    assert [(e.action, e.outcome) for e in evs] == [("leak_blocked", "denied"), ("download_anonymized", "denied")]
    assert evs[0].details["findings"] == 1 and evs[1].details == {"error_code": "leak_blocked"}


# ------------------------------------------------------------------ failures
def test_failed_actions_are_recorded(app):
    c = client_for(app, "alice")
    bob = client_for(app, "bob")
    bobs_job = bob.post("/api/anonymize", data={"sql": "SELECT a FROM t"}, headers=csrf(bob)).json()["job_id"]
    start = last_id(app)

    c.post("/api/anonymize", data={"sql": "SELECT 'unterminated"}, headers=csrf(c))
    c.post("/api/anonymize", data={"sql": "SELECT tbl_0001"}, headers=csrf(c))
    c.post("/api/anonymize", data={"sql": "SELECT 1"},
           files={"extend_file": ("m.json", b"{not json", "application/json")}, headers=csrf(c))
    c.post("/api/deanonymize", data={"sql": "SELECT 1", "mapping_job": bobs_job}, headers=csrf(c))
    c.get(f"/api/jobs/{bobs_job}/mapping.json")
    c.post("/api/account/password", json={"current_password": "nope nope nope", "new_password": "x" * 20},
           headers=csrf(c))

    alice = user_id(app, "alice")
    evs = new_events(app, start)
    assert [(e.action, e.outcome, e.details.get("error_code")) for e in evs] == [
        ("anonymize_rejected", "error", "sql_lex_error"),
        ("anonymize_rejected", "error", "placeholder_collision"),
        ("anonymize_rejected", "error", "invalid_mapping"),
        ("deanonymize", "denied", "not_found"),
        ("download_mapping", "denied", "not_found"),
        ("password_changed", "error", "wrong_password"),
    ]
    assert all(e.user_id == alice for e in evs)
    # attempts at bob's job are attributed to alice and point at the job id she tried
    assert evs[3].job_id == uuid.UUID(bobs_job) and evs[4].job_id == uuid.UUID(bobs_job)
    # nothing was stored for the rejected anonymizations
    with app.state.session_factory() as db:
        assert db.scalar(select(Job).where(Job.user_id == alice)) is None


def test_password_change_success_event(app):
    add_user(app, "newbie", must_change=True)
    c = client_for(app, "newbie")
    start = last_id(app)
    c.post("/api/account/password", headers=csrf(c),
           json={"current_password": "correct horse battery staple", "new_password": "another long passphrase"})
    (e,) = new_events(app, start)
    assert (e.action, e.outcome, e.details) == ("password_changed", "ok", {"forced": True})


def test_purge_records_job_expired_for_the_owner(app):
    c = client_for(app, "alice")
    job_id = uuid.UUID(c.post("/api/anonymize", data={"sql": SQL}, headers=csrf(c)).json()["job_id"])
    with app.state.session_factory() as db:
        db.get(Job, job_id).expires_at = datetime.now(timezone.utc) - timedelta(seconds=1)
        db.commit()
    start = last_id(app)
    purge_expired(app.state.session_factory)
    (e,) = new_events(app, start)
    assert (e.action, e.outcome, e.user_id, e.job_id) == ("job_expired", "ok", user_id(app, "alice"), job_id)
    assert e.details == {"by": "purge"}


def test_cli_account_changes_are_recorded(tmp_path, monkeypatch):
    from sqlalchemy.orm import sessionmaker

    from app.cli import main as cli
    from app.db import Base, make_engine

    url = f"sqlite+pysqlite:///{tmp_path / 'cli.sqlite3'}"
    engine = make_engine(url)
    Base.metadata.create_all(engine)
    monkeypatch.setenv("DATABASE_URL", url)
    cli(["create-user", "carol", "--admin"])
    cli(["disable-user", "carol"])
    cli(["enable-user", "carol"])
    cli(["set-password", "carol"])
    with sessionmaker(engine)() as db:
        evs = db.scalars(select(AuditEvent).order_by(AuditEvent.id)).all()
        assert [(e.action, e.details) for e in evs] == [
            ("user_created", {"role": "admin", "by": "cli"}),
            ("user_disabled", {"by": "cli"}),
            ("user_enabled", {"by": "cli"}),
            ("password_reset", {"by": "cli"}),
        ]


# ------------------------------------------------------------------ the details guard
@pytest.mark.parametrize(
    "details",
    [
        {"table": "Customers"},  # strings only under known keys
        {"error_code": "SELECT * FROM Customers WHERE x = 'a very long value indeed'"},  # not a code
        {"error_code": "line\nbreak"},
        {"names": ["Customers"]},  # no lists
        {"by_prefix": {"col": "3"}},  # dict values must be ints
        {"Bad-Key": 1},
    ],
)
def test_safe_details_rejects_anything_that_could_carry_names(details):
    with pytest.raises(ValueError):
        safe_details(details)


def test_safe_details_accepts_counts_flags_and_codes():
    d = {"placeholders": 3, "leak_ok": True, "ratio": 0.5, "none": None, "by_prefix": {"col": 2},
         "error_code": "sql_lex_error", "encoding": "UTF-16 LE (BOM)"}
    assert safe_details(d) == d


# ------------------------------------------------------------------ nothing sensitive anywhere
def test_full_cycle_leaves_no_names_in_audit_metadata_or_logs(app, caplog):
    caplog.set_level(logging.DEBUG)
    c = client_for(app, "alice")
    body = c.post("/api/anonymize", data={"sql": SQL, "extra_allowlist": "AllowlistedSecretName"},
                  headers=csrf(c)).json()
    job_id = body["job_id"]
    ai = body["anonymized_sql"].replace("a_0001", "renamed") + " -- AI comment col_0001"
    restored = c.post("/api/deanonymize", data={"sql": ai, "mapping_job": job_id}, headers=csrf(c)).json()
    assert "ZanzibarLedger" in restored["restored_sql"]  # the cycle really carried the names
    c.get(f"/api/jobs/{job_id}/mapping.json")
    c.get(f"/api/jobs/{restored['job_id']}/restored.sql")
    c.post("/api/anonymize", data={"sql": SQL + " 'unterminated"}, headers=csrf(c))

    with app.state.engine.connect() as conn:
        audit_dump = json.dumps([list(map(str, r)) for r in conn.execute(text("SELECT * FROM audit_events"))])
        # every jobs column that is NOT encrypted
        plain_cols = ("id, user_id, kind, parent_job_id, created_at, expires_at, source_sha256, source_encoding, "
                      "original_chars, stripped_chars, output_chars, placeholder_counts, options, leak_ok, report_counts")
        jobs_dump = json.dumps([list(map(str, r)) for r in conn.execute(text(f"SELECT {plain_cols} FROM jobs"))])
    logs = "\n".join(r.getMessage() for r in caplog.records if not r.name.startswith("httpx"))
    for where, blob in (("audit", audit_dump), ("jobs metadata", jobs_dump), ("logs", logs)):
        for secret in SECRETS + ("AllowlistedSecretName", "col_0001", "renamed"):
            if secret == "zq" and where != "audit":
                continue  # two letters: too short to grep meaningfully outside JSON values
            assert secret not in blob, f"{secret!r} found in {where}"


# ------------------------------------------------------------------ admin API
def test_audit_api_is_admin_only(app):
    c = client_for(app, "alice")
    r = c.get("/api/admin/audit")
    assert r.status_code == 403 and r.json()["error"]["code"] == "forbidden"


def test_admin_sees_metadata_only(app):
    alice = client_for(app, "alice")
    body = alice.post("/api/anonymize", data={"sql": SQL}, headers=csrf(alice)).json()
    alice.get(f"/api/jobs/{body['job_id']}/mapping.json")
    root = client_for(app, "root")
    page = root.get("/api/admin/audit").json()
    assert page["actions"] == list(ACTIONS) and page["pages"] == 1
    actions = [(i["action"], i["username"]) for i in page["items"]]
    assert actions[:2] == [("login", "root"), ("download_mapping", "alice")]
    for secret in SECRETS[:5] + (body["anonymized_sql"],):
        assert secret not in json.dumps(page)
    # an admin cannot read another user's job content either
    assert root.get(f"/api/jobs/{body['job_id']}/mapping.json").status_code == 404


def test_admin_filters(app):
    alice = client_for(app, "alice")
    alice.post("/api/anonymize", data={"sql": "SELECT a FROM t"}, headers=csrf(alice))
    root = client_for(app, "root")
    by_user = root.get("/api/admin/audit?user=ALICE").json()["items"]
    assert {i["username"] for i in by_user} == {"alice"}
    by_action = root.get("/api/admin/audit?action=anonymize").json()["items"]
    assert [i["action"] for i in by_action] == ["anonymize"]
    tomorrow = (datetime.now(timezone.utc) + timedelta(days=1)).date().isoformat()
    assert root.get(f"/api/admin/audit?from={tomorrow}").json()["items"] == []
    assert len(root.get(f"/api/admin/audit?to={tomorrow}").json()["items"]) >= 3
    r = root.get("/api/admin/audit?action=drop_table")
    assert r.status_code == 400 and r.json()["error"]["code"] == "bad_filter"
