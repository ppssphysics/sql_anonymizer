"""Authentication: login, lockout, forced password change, logout, route protection, CLI."""

from __future__ import annotations

import io
import re
from datetime import datetime, timedelta, timezone

import pytest
from conftest import TEST_PASSWORD, add_user, login, make_test_app
from fastapi.testclient import TestClient

import app.auth as auth
from app.cli import main as cli
from app.db import User
from app.deps import AdminUser

# Logout is deliberately open too: logging out of an expired session must not fail, and it can
# only ever clear the caller's own session.
OPEN_ROUTES = {("GET", "/api/healthz"), ("GET", "/api/session"), ("POST", "/api/login"),
               ("POST", "/api/logout")}


@pytest.fixture()
def app():
    a = make_test_app(LOGIN_MAX_FAILURES=3, LOGIN_LOCK_MINUTES=15)
    add_user(a, "alice")
    return a


@pytest.fixture()
def client(app):
    return TestClient(app, base_url="https://testserver")


def token(client) -> dict[str, str]:
    return {"X-CSRF-Token": client.get("/api/session").json()["csrf_token"]}


def get_user(app, name: str) -> User:
    with app.state.session_factory() as db:
        user = db.query(User).filter_by(username=name).one()
        db.expunge(user)
        return user


def update_user(app, name: str, **fields) -> None:
    with app.state.session_factory() as db:
        user = db.query(User).filter_by(username=name).one()
        for k, v in fields.items():
            setattr(user, k, v)
        db.commit()


# ------------------------------------------------------------------ login
def test_login_success_returns_session_and_new_csrf(client):
    before = client.get("/api/session").json()
    assert before["authenticated"] is False and before["user"] is None
    r = login(client)
    assert r.status_code == 200
    body = r.json()
    assert body["authenticated"] is True
    assert body["user"] == {"username": "alice", "role": "user", "must_change_password": False}
    # session fixation: a brand new session (new CSRF token) after login
    assert body["csrf_token"] != before["csrf_token"]
    assert client.get("/api/session").json()["user"]["username"] == "alice"


def test_username_is_case_insensitive(client):
    assert login(client, "  ALICE ").status_code == 200


def test_failed_logins_are_indistinguishable(app, client):
    add_user(app, "disabled", active=False)
    add_user(app, "locked")
    update_user(app, "locked", locked_until=datetime.now(timezone.utc) + timedelta(minutes=10))
    cases = [("nobody", TEST_PASSWORD), ("alice", "wrong password!!"), ("disabled", TEST_PASSWORD),
             ("locked", TEST_PASSWORD)]
    responses = [login(client, u, p) for u, p in cases]
    assert {r.status_code for r in responses} == {401}
    assert len({r.text for r in responses}) == 1
    assert responses[0].json()["error"] == {"code": "login_failed", "message": auth.LOGIN_FAILED_MESSAGE}


def test_every_failure_path_does_one_hash_verification(app, client, monkeypatch):
    add_user(app, "disabled", active=False)
    calls = []
    real = auth.verify_password
    monkeypatch.setattr(auth, "verify_password", lambda h, p: calls.append(1) or real(h, p))
    for user in ("nobody", "alice", "disabled"):
        calls.clear()
        login(client, user, "wrong password!!")
        assert len(calls) == 1, user


def test_lockout_after_max_failures_then_unlock(app, client):
    for _ in range(3):
        assert login(client, "alice", "wrong password!!").status_code == 401
    assert get_user(app, "alice").locked_until is not None
    # locked: even the right password is refused, with the same answer
    r = login(client)
    assert r.status_code == 401 and r.json()["error"]["code"] == "login_failed"
    # the lock expires
    update_user(app, "alice", locked_until=datetime.now(timezone.utc) - timedelta(seconds=1))
    assert login(client).status_code == 200
    user = get_user(app, "alice")
    assert user.failed_logins == 0 and user.locked_until is None and user.last_login_at is not None


def test_success_resets_the_failure_counter(app, client):
    login(client, "alice", "wrong password!!")
    login(client, "alice", "wrong password!!")
    assert login(client).status_code == 200
    assert get_user(app, "alice").failed_logins == 0


def test_login_requires_csrf(client):
    client.get("/api/session")
    r = client.post("/api/login", json={"username": "alice", "password": TEST_PASSWORD})
    assert r.status_code == 403 and r.json()["error"]["code"] == "csrf_failed"


def test_login_validation_does_not_echo_password(client):
    r = client.post("/api/login", json={"username": "alice", "password": "x" * 2000}, headers=token(client))
    assert r.status_code == 400 and "xxxx" not in r.text


# ------------------------------------------------------------------ session lifecycle
def test_logout_clears_the_session(client):
    login(client)
    r = client.post("/api/logout", headers=token(client))
    assert r.status_code == 204
    assert client.get("/api/session").json()["authenticated"] is False
    assert client.get("/api/jobs").status_code == 401


def test_disabling_a_user_takes_effect_on_the_next_request(app, client):
    login(client)
    assert client.get("/api/jobs").status_code == 200
    update_user(app, "alice", is_active=False)
    r = client.get("/api/jobs")
    assert r.status_code == 401 and r.json()["error"]["code"] == "not_authenticated"
    assert client.get("/api/session").json()["authenticated"] is False


def test_session_cookie_slides_with_activity(app, client, monkeypatch):
    import app.deps as deps

    login(client)
    now = [1_000_000.0]
    monkeypatch.setattr(deps, "_clock", lambda: now[0])
    first = client.get("/api/jobs")
    assert "sqlanon_session=" in first.headers.get("set-cookie", "")
    assert "set-cookie" not in client.get("/api/jobs").headers  # same 5-minute step: no rewrite
    now[0] += 301
    assert "Max-Age=28800" in client.get("/api/jobs").headers["set-cookie"]  # renewed


# ------------------------------------------------------------------ forced password change
def test_temporary_password_must_be_changed_first(app, client):
    add_user(app, "newbie", must_change=True)
    r = login(client, "newbie")
    assert r.status_code == 200 and r.json()["user"]["must_change_password"] is True
    for method, path in (("GET", "/api/jobs"), ("GET", "/api/config"), ("POST", "/api/anonymize")):
        r = client.request(method, path, headers=token(client), data={"sql": "SELECT 1"} if method == "POST" else None)
        assert r.status_code == 403 and r.json()["error"]["code"] == "password_change_required", path

    r = client.post("/api/account/password", headers=token(client),
                    json={"current_password": TEST_PASSWORD, "new_password": "a brand new passphrase"})
    assert r.status_code == 204
    assert client.get("/api/session").json()["user"]["must_change_password"] is False
    assert client.get("/api/jobs").status_code == 200
    # the new password works, the old one does not
    other = TestClient(app, base_url="https://testserver")
    assert login(other, "newbie").status_code == 401
    assert login(other, "newbie", "a brand new passphrase").status_code == 200


@pytest.mark.parametrize(
    "current, new, code",
    [
        ("not my password", "a brand new passphrase", "wrong_password"),
        (TEST_PASSWORD, "short", "password_policy"),
        (TEST_PASSWORD, TEST_PASSWORD, "password_policy"),
    ],
)
def test_password_change_rules(client, current, new, code):
    login(client)
    r = client.post("/api/account/password", headers=token(client),
                    json={"current_password": current, "new_password": new})
    assert r.status_code == 400 and r.json()["error"]["code"] == code


# ------------------------------------------------------------------ route protection
def _all_routes(app) -> set[tuple[str, str]]:
    spec = app.openapi()
    return {(m.upper(), p) for p, ops in spec["paths"].items() for m in ops}


def test_every_route_requires_login_except_the_open_ones(client):
    routes = _all_routes(client.app)
    assert OPEN_ROUTES <= routes
    headers = token(client)  # CSRF passes, so only authentication can refuse
    for method, path in sorted(routes - OPEN_ROUTES):
        url = path.replace("{job_id}", "00000000-0000-0000-0000-000000000000")
        r = client.request(method, url, headers=headers)
        assert r.status_code == 401, f"{method} {path} -> {r.status_code}"
        assert r.json()["error"]["code"] == "not_authenticated"


def test_open_routes_answer_without_login(client):
    assert client.get("/api/healthz").status_code == 200
    assert client.get("/api/session").status_code == 200
    assert login(client, "nobody").status_code == 401  # reachable, just refused


def test_admin_only_dependency(app):
    from fastapi import APIRouter

    probe = APIRouter()

    @probe.get("/api/_admin_probe")
    def _probe(user: AdminUser) -> dict:
        return {"ok": user.username}

    app.include_router(probe)
    add_user(app, "root", role="admin")
    c = TestClient(app, base_url="https://testserver")
    login(c, "alice")
    assert c.get("/api/_admin_probe").status_code == 403
    login(c, "root")
    assert c.get("/api/_admin_probe").json() == {"ok": "root"}


# ------------------------------------------------------------------ CLI
@pytest.fixture()
def cli_db(tmp_path, monkeypatch):
    from app.db import Base, make_engine

    url = f"sqlite+pysqlite:///{tmp_path / 'cli.sqlite3'}"
    Base.metadata.create_all(make_engine(url))
    monkeypatch.setenv("DATABASE_URL", url)
    return url


def test_cli_create_user_prints_a_temporary_password_once(cli_db, capsys):
    assert cli(["create-user", "Carol", "--admin"]) == 0
    out = capsys.readouterr().out
    password = re.search(r"Temporary password for carol: (\S+)", out).group(1)
    assert len(password) >= 12

    from sqlalchemy.orm import sessionmaker

    from app.db import make_engine
    from app.repositories import UserRepository

    with sessionmaker(make_engine(cli_db))() as db:
        user = UserRepository(db).get_by_username("carol")
        assert user.role == "admin" and user.must_change_password
        assert password not in user.password_hash and auth.verify_password(user.password_hash, password)

    with pytest.raises(SystemExit, match="already exists"):
        cli(["create-user", "carol"])
    with pytest.raises(SystemExit, match="Usernames are"):
        cli(["create-user", "bad name!"])


def test_cli_password_from_stdin_and_policy(cli_db, monkeypatch, capsys):
    monkeypatch.setattr("sys.stdin", io.StringIO("short\n"))
    with pytest.raises(SystemExit, match="at least 12"):
        cli(["create-user", "dave", "--password-stdin"])
    monkeypatch.setattr("sys.stdin", io.StringIO("a long enough passphrase\n"))
    assert cli(["create-user", "dave", "--password-stdin"]) == 0
    assert "Temporary password" not in capsys.readouterr().out  # not generated, not printed


def test_cli_disable_enable_and_reset(cli_db, capsys):
    cli(["create-user", "erin"])
    assert cli(["disable-user", "erin"]) == 0
    assert cli(["enable-user", "ERIN"]) == 0
    assert cli(["set-password", "erin"]) == 0
    assert "Temporary password for erin" in capsys.readouterr().out
    with pytest.raises(SystemExit, match="no user named"):
        cli(["disable-user", "nobody"])
