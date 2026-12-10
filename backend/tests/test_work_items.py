"""Work items ("jobs" in the UI): details, lifecycle, runs, ownership, encryption, expiry."""

from __future__ import annotations

import json
import uuid
from datetime import datetime, timedelta, timezone

import pytest
from conftest import add_user, login, make_test_app
from fastapi.testclient import TestClient
from sqlalchemy import select, text

from app.db import AuditEvent, WorkItem
from app.purge import purge_expired

DETAILS = {
    "title": "Speed up the ZanzibarLedger month-end report",
    "purpose": "optimization",
    "reference": "CHG-4242",
    "target": "FinanceVault on PRD-SQL07",
    "notes": "Slow since the QuuxSecretColumn index was dropped.",
}
SECRETS = ("ZanzibarLedger", "CHG-4242", "FinanceVault", "PRD-SQL07", "QuuxSecretColumn")
SQL = "SELECT c.CustomerName FROM dbo.Customers c WHERE c.Region = 'EMEA'"


@pytest.fixture()
def app():
    a = make_test_app()
    add_user(a, "alice")
    add_user(a, "bob")
    return a


def client_for(app, name: str = "alice") -> TestClient:
    c = TestClient(app, base_url="https://testserver")
    assert login(c, name).status_code == 200
    return c


def csrf(c: TestClient) -> dict[str, str]:
    return {"X-CSRF-Token": c.get("/api/session").json()["csrf_token"]}


def create(c: TestClient, **overrides) -> dict:
    r = c.post("/api/work-items", json={**DETAILS, **overrides}, headers=csrf(c))
    assert r.status_code == 201, r.text
    return r.json()


def anonymize(c: TestClient, item_id: str | None, sql: str = SQL, **fields) -> dict:
    data = {"sql": sql, **fields}
    if item_id:
        data["work_item_id"] = item_id
    r = c.post("/api/anonymize", data=data, headers=csrf(c))
    assert r.status_code == 200, r.text
    return r.json()


def restore(c: TestClient, sql: str, **fields):
    return c.post("/api/deanonymize", data={"sql": sql, **fields}, headers=csrf(c))


def dump(app) -> str:
    with app.state.engine.connect() as conn:
        return json.dumps([list(map(str, r)) for t in ("work_items", "jobs", "audit_events")
                           for r in conn.execute(text(f"SELECT * FROM {t}"))])


# ------------------------------------------------------------------ create / read / update / delete
def test_create_and_read_a_job(app):
    c = client_for(app)
    item = create(c)
    assert {k: item[k] for k in ("title", "purpose", "reference", "target", "notes")} == DETAILS
    assert item["status"] == "draft" and item["runs"] == [] and item["has_mapping"] is False
    assert c.get(f"/api/work-items/{item['id']}").json()["title"] == DETAILS["title"]
    # the details are ciphertext in the database, and never in the audit trail
    for secret in SECRETS:
        assert secret not in dump(app), secret
    with app.state.session_factory() as db:
        e = db.scalars(select(AuditEvent).where(AuditEvent.action == "job_created")).one()
        assert e.details == {"work_item": item["id"], "purpose": "optimization"}


def test_optional_fields_and_whitespace(app):
    c = client_for(app)
    item = create(c, reference="   ", target=None, notes="")
    assert item["reference"] is None and item["target"] is None and item["notes"] is None


@pytest.mark.parametrize("body", [{"title": "", "purpose": "other"}, {"title": "x", "purpose": "DROP TABLE"},
                                  {"purpose": "other"}, {"title": "x" * 201, "purpose": "other"}])
def test_invalid_details_are_refused_without_echo(app, body):
    c = client_for(app)
    r = c.post("/api/work-items", json=body, headers=csrf(c))
    assert r.status_code == 400 and "DROP TABLE" not in r.text


def test_update_a_job(app):
    c = client_for(app)
    item = create(c)
    r = c.patch(f"/api/work-items/{item['id']}", json={"notes": "Fixed with an index", "purpose": "review"},
                headers=csrf(c))
    assert r.json()["notes"] == "Fixed with an index" and r.json()["purpose"] == "review"
    assert r.json()["title"] == DETAILS["title"]  # untouched
    r = c.patch(f"/api/work-items/{item['id']}", json={"title": "  "}, headers=csrf(c))
    assert r.status_code == 400 and r.json()["error"]["code"] == "title_required"
    with app.state.session_factory() as db:
        e = db.scalars(select(AuditEvent).where(AuditEvent.action == "job_updated")).one()
        assert e.details == {"work_item": item["id"], "fields": 2, "purpose": "review"}


def test_delete_a_job_removes_details_and_content(app):
    c = client_for(app)
    item = create(c)
    run = anonymize(c, item["id"])
    assert c.delete(f"/api/work-items/{item['id']}", headers=csrf(c)).status_code == 204
    assert c.get(f"/api/work-items/{item['id']}").status_code == 404
    assert c.get("/api/work-items").json()["items"] == []
    assert c.get(f"/api/jobs/{run['job_id']}/mapping.json").status_code == 410
    with app.state.engine.connect() as conn:
        row = conn.execute(text("SELECT title_enc, notes_enc, deleted_at FROM work_items")).one()
        assert row[0] is None and row[1] is None and row[2] is not None
        assert conn.execute(text("SELECT mapping_enc FROM jobs")).scalar() is None
        assert conn.execute(text("SELECT count(*) FROM jobs")).scalar() == 1  # metadata kept


# ------------------------------------------------------------------ list
def test_list_search_filter_and_paginate(app):
    import app.routers.work_items as wi

    c = client_for(app)
    create(c, title="First", reference="INC-1", target="SalesDB", purpose="debugging")
    create(c, title="Second", reference="INC-2", target="HRDB", purpose="optimization")
    third = create(c, title="Third", reference=None, target="SalesDB", purpose="optimization")
    listing = c.get("/api/work-items").json()
    assert [i["title"] for i in listing["items"]] == ["Third", "Second", "First"]  # latest activity first
    assert listing["total"] == 3
    assert [i["title"] for i in c.get("/api/work-items?q=salesdb").json()["items"]] == ["Third", "First"]
    assert [i["title"] for i in c.get("/api/work-items?q=INC-2").json()["items"]] == ["Second"]
    assert [i["title"] for i in c.get("/api/work-items?purpose=optimization").json()["items"]] == ["Third", "Second"]
    anonymize(c, None)  # an untitled job, created implicitly
    # activity moves a job to the top
    anonymize(c, third["id"])
    assert c.get("/api/work-items").json()["items"][0]["title"] == "Third"
    old = wi.PAGE_SIZE
    wi.PAGE_SIZE = 2
    try:
        p2 = c.get("/api/work-items?page=2").json()
    finally:
        wi.PAGE_SIZE = old
    assert p2["pages"] == 2 and p2["total"] == 4 and len(p2["items"]) == 2


# ------------------------------------------------------------------ runs and status
def test_status_follows_the_runs(app, monkeypatch):
    c = client_for(app)
    item = create(c)
    assert item["status"] == "draft"
    run = anonymize(c, item["id"])
    detail = c.get(f"/api/work-items/{item['id']}").json()
    assert detail["status"] == "anonymized" and detail["anonymize_runs"] == 1 and detail["placeholders"] == 5
    assert detail["latest_anonymize"]["job_id"] == run["job_id"] and detail["has_mapping"] is True

    ai = run["anonymized_sql"].replace("a_0001", "x")
    r = restore(c, ai, work_item_id=item["id"])  # no mapping given: the job's latest one
    assert r.status_code == 200 and "CustomerName" in r.json()["restored_sql"]
    assert c.get(f"/api/work-items/{item['id']}").json()["status"] == "restored"

    restore(c, ai.replace("col_0001", "col_001"), work_item_id=item["id"])
    detail = c.get(f"/api/work-items/{item['id']}").json()
    assert detail["status"] == "needs_review" and detail["restore_runs"] == 2
    assert [r["kind"] for r in detail["runs"]] == ["restore", "restore", "anonymize"]  # newest first
    assert all(r["work_item_id"] == item["id"] for r in detail["runs"])

    # a revised script, anonymized again: back to "anonymized"
    anonymize(c, item["id"], sql=SQL + " ORDER BY c.CustomerName")
    assert c.get(f"/api/work-items/{item['id']}").json()["status"] == "anonymized"

    import app.routers.anonymize as route_module
    from sqlanon.leakcheck import LeakFinding, LeakReport

    real = route_module.anonymize

    def leaky(*args, **kwargs):
        res = real(*args, **kwargs)
        res.leak_report = LeakReport(ok=False, findings=[LeakFinding(1, 8, "col_0001", "CustomerName", "exact")])
        return res

    monkeypatch.setattr(route_module, "anonymize", leaky)
    anonymize(c, item["id"])
    assert c.get(f"/api/work-items/{item['id']}").json()["status"] == "blocked"


def test_a_job_continues_its_mapping_by_default(app):
    c = client_for(app)
    item = create(c)
    first = anonymize(c, item["id"], sql="SELECT Name FROM dbo.Customers")
    second = anonymize(c, item["id"], sql="SELECT Email, Name FROM dbo.Customers")
    assert first["anonymized_sql"] == "SELECT col_0001 FROM dbo.obj_0001"
    assert second["anonymized_sql"] == "SELECT col_0002, col_0001 FROM dbo.obj_0001"  # same placeholders
    fresh = anonymize(c, item["id"], sql="SELECT Email FROM dbo.Customers", continue_mapping="false")
    assert fresh["anonymized_sql"] == "SELECT col_0001 FROM dbo.obj_0001"
    detail = c.get(f"/api/work-items/{item['id']}").json()
    by_id = {r["job_id"]: r for r in detail["runs"]}
    assert by_id[second["job_id"]]["parent_job_id"] == first["job_id"]
    assert by_id[fresh["job_id"]]["parent_job_id"] is None


def test_restore_without_any_mapping_in_the_job_is_refused(app):
    c = client_for(app)
    item = create(c)
    r = restore(c, "SELECT col_0001", work_item_id=item["id"])
    assert r.status_code == 400 and r.json()["error"]["code"] == "mapping_required"


def test_restore_by_mapping_run_joins_that_runs_job(app):
    c = client_for(app)
    item = create(c)
    run = anonymize(c, item["id"])
    r = restore(c, run["anonymized_sql"], mapping_job=run["job_id"])
    assert r.status_code == 200
    assert c.get(f"/api/work-items/{item['id']}").json()["restore_runs"] == 1


def test_runs_without_a_job_get_an_untitled_one(app):
    c = client_for(app)
    run = anonymize(c, None)
    items = c.get("/api/work-items").json()["items"]
    assert len(items) == 1 and items[0]["title"] is None and items[0]["purpose"] == "other"
    assert items[0]["latest_anonymize"]["job_id"] == run["job_id"]


# ------------------------------------------------------------------ ownership
def test_other_users_jobs_do_not_exist(app):
    alice, bob = client_for(app, "alice"), client_for(app, "bob")
    item = create(alice)
    anonymize(alice, item["id"])
    assert bob.get("/api/work-items").json()["items"] == []
    assert bob.get(f"/api/work-items/{item['id']}").status_code == 404
    assert bob.patch(f"/api/work-items/{item['id']}", json={"notes": "x"}, headers=csrf(bob)).status_code == 404
    assert bob.delete(f"/api/work-items/{item['id']}", headers=csrf(bob)).status_code == 404
    r = bob.post("/api/anonymize", data={"sql": SQL, "work_item_id": item["id"]}, headers=csrf(bob))
    assert r.status_code == 404
    r = restore(bob, "SELECT 1", work_item_id=item["id"])
    assert r.status_code == 404


# ------------------------------------------------------------------ expiry
def test_activity_extends_expiry_and_expired_details_are_purged(app):
    c = client_for(app)
    item = create(c)
    created_expiry = datetime.fromisoformat(item["expires_at"])
    anonymize(c, item["id"])
    after = datetime.fromisoformat(c.get(f"/api/work-items/{item['id']}").json()["expires_at"])
    assert after >= created_expiry

    with app.state.session_factory() as db:
        wi = db.get(WorkItem, uuid.UUID(item["id"]))
        wi.expires_at = datetime.now(timezone.utc) - timedelta(minutes=1)
        db.commit()
    purge_expired(app.state.session_factory)
    detail = c.get(f"/api/work-items/{item['id']}").json()
    assert detail["title"] is None and detail["notes"] is None and detail["status"] == "expired"
    with app.state.session_factory() as db:
        e = db.scalars(select(AuditEvent).where(AuditEvent.action == "job_expired",
                                                AuditEvent.job_id.is_(None))).one()
        assert e.details == {"by": "purge", "work_item": item["id"]}


def test_audit_never_contains_the_details(app):
    c = client_for(app)
    item = create(c)
    c.patch(f"/api/work-items/{item['id']}", json={"title": "ZanzibarLedger again"}, headers=csrf(c))
    run = anonymize(c, item["id"])
    restore(c, run["anonymized_sql"], work_item_id=item["id"])
    c.delete(f"/api/work-items/{item['id']}", headers=csrf(c))
    with app.state.engine.connect() as conn:
        audit = json.dumps([list(map(str, r)) for r in conn.execute(text("SELECT * FROM audit_events"))])
    for secret in SECRETS:
        assert secret not in audit
    assert audit.count(item["id"]) >= 5  # created, updated, anonymize, deanonymize, deleted
