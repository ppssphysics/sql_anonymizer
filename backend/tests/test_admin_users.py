"""Admin user management: list, create, reset password, disable/enable, change role."""

from __future__ import annotations

import json
import logging
from datetime import datetime, timedelta, timezone

import pytest
from conftest import add_user, login, make_test_app
from fastapi.testclient import TestClient
from sqlalchemy import select, text

from app.db import AuditEvent, User


@pytest.fixture()
def app():
    a = make_test_app()
    add_user(a, "root", role="admin")
    add_user(a, "alice")
    return a


def client_for(app, name: str) -> TestClient:
    c = TestClient(app, base_url="https://testserver")
    assert login(c, name).status_code == 200
    return c


def csrf(c: TestClient) -> dict[str, str]:
    return {"X-CSRF-Token": c.get("/api/session").json()["csrf_token"]}


def user_id(app, name: str) -> str:
    with app.state.session_factory() as db:
        return str(db.scalar(select(User.id).where(User.username == name)))


def last_event(app) -> AuditEvent:
    with app.state.session_factory() as db:
        e = db.scalars(select(AuditEvent).order_by(AuditEvent.id.desc())).first()
        db.expunge(e)
        return e


@pytest.fixture()
def root(app):
    return client_for(app, "root")


# ------------------------------------------------------------------ access
@pytest.mark.parametrize(
    "method, path",
    [
        ("GET", "/api/admin/users"),
        ("POST", "/api/admin/users"),
        ("POST", "/api/admin/users/00000000-0000-0000-0000-000000000000/reset-password"),
        ("PATCH", "/api/admin/users/00000000-0000-0000-0000-000000000000"),
    ],
)
def test_non_admins_are_refused(app, method, path):
    c = client_for(app, "alice")
    r = c.request(method, path, headers=csrf(c), json={"username": "x", "is_active": False})
    assert r.status_code == 403 and r.json()["error"]["code"] == "forbidden"
    anonymous = TestClient(app, base_url="https://testserver")
    assert anonymous.request(method, path, headers=csrf(anonymous), json={}).status_code == 401


# ------------------------------------------------------------------ list
def test_list_users(app, root):
    with app.state.session_factory() as db:
        db.execute(text("UPDATE users SET locked_until = :t WHERE username = 'alice'"),
                   {"t": (datetime.now(timezone.utc) + timedelta(minutes=5)).isoformat()})
        db.commit()
    items = root.get("/api/admin/users").json()["items"]
    assert [u["username"] for u in items] == ["alice", "root"]
    alice = items[0]
    assert alice["role"] == "user" and alice["is_active"] is True and alice["locked"] is True
    assert set(alice) == {"id", "username", "role", "is_active", "locked", "locked_until",
                          "must_change_password", "created_at", "last_login_at"}
    assert "password_hash" not in json.dumps(items)
    assert items[1]["last_login_at"] is not None  # root just logged in


# ------------------------------------------------------------------ create
def test_create_user_returns_a_one_time_password_that_works(app, root, caplog):
    caplog.set_level(logging.DEBUG)
    r = root.post("/api/admin/users", headers=csrf(root), json={"username": "  New.Person ", "role": "user"})
    assert r.status_code == 201
    body = r.json()
    temp = body["temporary_password"]
    assert body["user"]["username"] == "new.person" and body["user"]["must_change_password"] is True
    assert len(temp) >= 12
    e = last_event(app)
    assert (e.action, str(e.user_id), e.details) == (
        "user_created", body["user"]["id"], {"role": "user", "by": "admin", "admin": "root"})

    # the new user logs in with it and must change it first
    c = TestClient(app, base_url="https://testserver")
    assert login(c, "new.person", temp).json()["user"]["must_change_password"] is True
    assert c.get("/api/jobs").json()["error"]["code"] == "password_change_required"

    # never stored in clear, never logged, not in the audit trail
    with app.state.engine.connect() as conn:
        dump = json.dumps([list(map(str, row)) for t in ("users", "audit_events")
                           for row in conn.execute(text(f"SELECT * FROM {t}"))])
    assert temp not in dump
    assert temp not in "\n".join(rec.getMessage() for rec in caplog.records)


def test_create_admin(root):
    r = root.post("/api/admin/users", headers=csrf(root), json={"username": "boss", "role": "admin"})
    assert r.json()["user"]["role"] == "admin"


@pytest.mark.parametrize(
    "username, status, code",
    [("alice", 409, "username_taken"), ("ALICE", 409, "username_taken"),
     ("bad name!", 400, "invalid_username"), ("x", 400, "invalid_username")],
)
def test_create_user_rejects_bad_or_taken_names(root, username, status, code):
    r = root.post("/api/admin/users", headers=csrf(root), json={"username": username})
    assert r.status_code == status and r.json()["error"]["code"] == code


def test_create_requires_csrf(root):
    r = root.post("/api/admin/users", json={"username": "nocsrf"})
    assert r.status_code == 403 and r.json()["error"]["code"] == "csrf_failed"


# ------------------------------------------------------------------ reset
def test_reset_password_unlocks_and_forces_a_change(app, root):
    with app.state.session_factory() as db:
        db.execute(text("UPDATE users SET locked_until = :t, failed_logins = 3 WHERE username = 'alice'"),
                   {"t": (datetime.now(timezone.utc) + timedelta(minutes=5)).isoformat()})
        db.commit()
    r = root.post(f"/api/admin/users/{user_id(app, 'alice')}/reset-password", headers=csrf(root))
    assert r.status_code == 200
    body = r.json()
    assert body["user"]["locked"] is False and body["user"]["must_change_password"] is True
    e = last_event(app)
    assert (e.action, e.details) == ("password_reset", {"by": "admin", "admin": "root"})
    c = TestClient(app, base_url="https://testserver")
    assert login(c, "alice").status_code == 401  # the old password no longer works
    assert login(c, "alice", body["temporary_password"]).status_code == 200


def test_unknown_user_is_404(root):
    for method, path in (("POST", "/api/admin/users/not-a-uuid/reset-password"),
                         ("PATCH", "/api/admin/users/00000000-0000-0000-0000-000000000000")):
        r = root.request(method, path, headers=csrf(root), json={"is_active": False})
        assert r.status_code == 404, path


# ------------------------------------------------------------------ disable / enable / role
def test_disable_takes_effect_immediately_and_enable_restores(app, root):
    alice = client_for(app, "alice")
    assert alice.get("/api/jobs").status_code == 200
    uid = user_id(app, "alice")
    r = root.patch(f"/api/admin/users/{uid}", headers=csrf(root), json={"is_active": False})
    assert r.json()["is_active"] is False
    assert (last_event(app).action, last_event(app).details) == ("user_disabled", {"by": "admin", "admin": "root"})
    assert alice.get("/api/jobs").status_code == 401  # her open session stops working
    assert login(TestClient(app, base_url="https://testserver"), "alice").status_code == 401

    root.patch(f"/api/admin/users/{uid}", headers=csrf(root), json={"is_active": True})
    assert last_event(app).action == "user_enabled"
    assert login(TestClient(app, base_url="https://testserver"), "alice").status_code == 200


def test_enable_unlocks_a_locked_active_account(app, root):
    with app.state.session_factory() as db:
        db.execute(text("UPDATE users SET locked_until = :t WHERE username = 'alice'"),
                   {"t": (datetime.now(timezone.utc) + timedelta(minutes=5)).isoformat()})
        db.commit()
    r = root.patch(f"/api/admin/users/{user_id(app, 'alice')}", headers=csrf(root), json={"is_active": True})
    assert r.json()["locked"] is False
    assert last_event(app).action == "user_enabled"


def test_change_role(app, root):
    uid = user_id(app, "alice")
    r = root.patch(f"/api/admin/users/{uid}", headers=csrf(root), json={"role": "admin"})
    assert r.json()["role"] == "admin"
    e = last_event(app)
    assert (e.action, e.details) == ("role_changed", {"role": "admin", "by": "admin", "admin": "root"})
    assert client_for(app, "alice").get("/api/admin/users").status_code == 200  # she is admin now
    # a no-op change records nothing
    before = last_event(app).id
    root.patch(f"/api/admin/users/{uid}", headers=csrf(root), json={"role": "admin"})
    assert last_event(app).id == before


@pytest.mark.parametrize("change", [{"is_active": False}, {"role": "user"}])
def test_admins_cannot_lock_themselves_out(app, root, change):
    r = root.patch(f"/api/admin/users/{user_id(app, 'root')}", headers=csrf(root), json=change)
    assert r.status_code == 400 and r.json()["error"]["code"] == "cannot_modify_self"
    assert root.get("/api/admin/users").status_code == 200  # still admin, still active


def test_validation_errors_do_not_echo_input(root):
    r = root.patch("/api/admin/users/00000000-0000-0000-0000-000000000000", headers=csrf(root),
                   json={"role": "SuperSecretRole"})
    assert r.status_code == 400 and "SuperSecretRole" not in r.text
