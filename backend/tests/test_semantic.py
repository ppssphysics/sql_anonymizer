"""Upcoming feature: semantic naming through an internal AI service (not active)."""

from __future__ import annotations

import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest
from conftest import add_user, login, make_test_app
from fastapi.testclient import TestClient
from sqlalchemy import select

import app.semantic as semantic
from app.config import Config, ConfigError
from app.db import AuditEvent
from app.semantic import (
    Entity,
    HttpSemanticNamer,
    NamingRequest,
    SemanticNamingError,
    availability,
    build_request,
    validate_aliases,
)
from sqlanon import anonymize

LONG = "k" * 40
DB = "postgresql+psycopg://u:p@db/x"
KEY = "7Rnl0X3m2u4Wb3lq0lYw4u3y6o3gU0b6pYw7r2Kx4mE="


# ------------------------------------------------------------------ configuration and availability
def test_not_available_in_this_version_whatever_the_configuration():
    cfg = Config(SECRET_KEY=LONG, DATABASE_URL=DB, DATA_ENCRYPTION_KEY=KEY, SEMANTIC_NAMING_ENABLED=True,
                 SEMANTIC_NAMING_URL="https://ai.internal.example")
    cfg.validate()
    assert semantic.IMPLEMENTED is False
    assert availability(cfg).__dict__ == {"available": False, "reason": "not_implemented"}


def test_availability_once_implemented(monkeypatch):
    monkeypatch.setattr(semantic, "IMPLEMENTED", True)
    base = dict(SECRET_KEY=LONG, DATABASE_URL=DB, DATA_ENCRYPTION_KEY=KEY)
    assert availability(Config(**base)).reason == "disabled"
    assert availability(Config(**base, SEMANTIC_NAMING_ENABLED=True)).reason == "not_configured"
    ready = Config(**base, SEMANTIC_NAMING_ENABLED=True, SEMANTIC_NAMING_URL="https://ai.internal")
    assert availability(ready).__dict__ == {"available": True, "reason": "ready"}


@pytest.mark.parametrize(
    "env, error",
    [
        ({"SEMANTIC_NAMING_ENABLED": "true"}, "not a valid URL"),
        ({"SEMANTIC_NAMING_ENABLED": "true", "SEMANTIC_NAMING_URL": "ftp://x"}, "not a valid URL"),
        ({"SEMANTIC_NAMING_ENABLED": "true", "SEMANTIC_NAMING_URL": "http://ai.internal"}, "must use https"),
        ({"SEMANTIC_NAMING_ENABLED": "true", "SEMANTIC_NAMING_URL": "https://ai.internal",
          "SEMANTIC_NAMING_TIMEOUT_SECONDS": "0"}, "between 1 and 300"),
    ],
)
def test_configuration_is_checked_at_start_up(env, error):
    with pytest.raises(ConfigError, match=error):
        Config.from_env({"SECRET_KEY": LONG, "DATABASE_URL": DB, "DATA_ENCRYPTION_KEY": KEY, **env})


def test_disabled_configuration_needs_nothing():
    c = Config.from_env({"SECRET_KEY": LONG, "DATABASE_URL": DB, "DATA_ENCRYPTION_KEY": KEY})
    assert c.SEMANTIC_NAMING_ENABLED is False and c.SEMANTIC_NAMING_URL == ""
    dev = Config.from_env({"SQLANON_ENV": "development", "SEMANTIC_NAMING_ENABLED": "true",
                           "SEMANTIC_NAMING_URL": "http://localhost:9000"})
    assert dev.SEMANTIC_NAMING_URL == "http://localhost:9000"  # plain http only in development


# ------------------------------------------------------------------ API
@pytest.fixture()
def client():
    app = make_test_app()
    add_user(app, "alice")
    c = TestClient(app, base_url="https://testserver")
    login(c, "alice")
    return c


def csrf(c):
    return {"X-CSRF-Token": c.get("/api/session").json()["csrf_token"]}


def test_ui_config_reports_the_feature_unavailable(client):
    assert client.get("/api/config").json()["semantic_naming"] == {"available": False, "reason": "not_implemented"}


def test_asking_for_it_is_refused_clearly_and_audited(client):
    r = client.post("/api/anonymize", data={"sql": "SELECT a FROM t", "preserve_semantics": "true"}, headers=csrf(client))
    assert r.status_code == 400
    assert r.json()["error"] == {
        "code": "semantic_naming_unavailable",
        "message": "Preserving semantic relationships is not available yet. Anonymize without this option.",
    }
    with client.app.state.session_factory() as db:
        e = db.scalars(select(AuditEvent).where(AuditEvent.action == "anonymize_rejected")).one()
        assert e.details["error_code"] == "semantic_naming_unavailable"
    # without the option nothing changes
    r = client.post("/api/anonymize", data={"sql": "SELECT a FROM t", "preserve_semantics": "false"}, headers=csrf(client))
    assert r.status_code == 200


# ------------------------------------------------------------------ what would be sent
def test_request_holds_identifier_names_only():
    res = anonymize("DECLARE @Secret INT; SELECT c.CustomerName, 42 FROM dbo.Customers c "
                    "JOIN #Stage s ON 1=1 WHERE c.Region = 'EMEA-Secret-Value'")
    req = build_request(res.mapping)
    names = {e.name for e in req.entities}
    assert names == {"c", "s", "CustomerName", "Customers", "Region"}  # aliases are identifiers too
    body = json.dumps(req.to_json())
    for never in ("EMEA-Secret-Value", "@Secret", "#Stage", "SELECT", "42"):
        assert never not in body
    assert req.to_json()["contract_version"] == 1


# ------------------------------------------------------------------ validation of proposals
REQ = NamingRequest(entities=[
    Entity("obj_0001", "table", "Customers"),
    Entity("col_0001", "column", "CustomerName"),
    Entity("col_0002", "column", "Region"),
    Entity("tbl_0002", "table", "SalesOrderHeader"),
    Entity("col_0003", "column", "Id"),
])


def test_good_proposals_are_accepted():
    res = validate_aliases(REQ, {"obj_0001": "party", "col_0001": "party_label", "col_0002": "area",
                                 "tbl_0002": "deal", "col_0003": "row_key"})
    assert res.accepted == {"obj_0001": "party", "col_0001": "party_label", "col_0002": "area",
                            "tbl_0002": "deal", "col_0003": "row_key"}
    assert res.rejected == {}


@pytest.mark.parametrize(
    "ref, alias, reason",
    [
        ("obj_0001", "customers", "contains_original"),
        ("obj_0001", "Cust_Omers", "contains_original"),
        ("col_0001", "the_customer_info", "contains_original"),  # a word of CustomerName
        ("tbl_0002", "order_header", "contains_original"),
        ("col_0002", "region_code", "contains_original"),
        ("obj_0001", "select", "keyword"),
        ("obj_0001", "tbl_0009", "placeholder_like"),
        ("obj_0001", "Party Table", "bad_format"),
        ("obj_0001", "x", "bad_format"),
        ("obj_0001", "9lives", "bad_format"),
        ("obj_0001", "a" * 41, "bad_format"),
    ],
)
def test_unsafe_proposals_are_rejected(ref, alias, reason):
    assert validate_aliases(REQ, {ref: alias}).rejected[ref] == reason


def test_duplicates_missing_and_unknown_refs():
    res = validate_aliases(REQ, {"obj_0001": "party", "tbl_0002": "party", "nope_1": "whatever"})
    assert res.accepted == {"obj_0001": "party"}
    assert res.rejected["tbl_0002"] == "duplicate"
    assert res.rejected["col_0001"] == "missing"
    assert "nope_1" not in res.rejected


# ------------------------------------------------------------------ HTTP client against a fake service
class FakeService(BaseHTTPRequestHandler):
    received: list[dict] = []
    mode = "ok"

    def log_message(self, *args):  # keep test output quiet
        pass

    def _send(self, status: int, body: bytes, headers: dict | None = None):
        self.send_response(status)
        for k, v in (headers or {"Content-Type": "application/json"}).items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if FakeService.mode == "redirect":
            return self._send(302, b"", {"Location": "https://elsewhere.example/health"})
        self._send(200, json.dumps({"status": "ok" if FakeService.mode != "unhealthy" else "starting"}).encode())

    def do_POST(self):
        length = int(self.headers.get("Content-Length", 0))
        body = json.loads(self.rfile.read(length))
        FakeService.received.append({"path": self.path, "auth": self.headers.get("Authorization"), "body": body})
        if FakeService.mode == "error":
            return self._send(500, b"{}")
        if FakeService.mode == "not_json":
            return self._send(200, b"<html>oops</html>")
        if FakeService.mode == "huge":
            return self._send(200, b"[" + b"0," * (semantic.MAX_RESPONSE_BYTES // 2) + b"0]")
        names = [{"ref": e["ref"], "alias": f"thing_{i}"} for i, e in enumerate(body["entities"])]
        self._send(200, json.dumps({"names": names}).encode())


@pytest.fixture()
def service():
    FakeService.received = []
    FakeService.mode = "ok"
    server = HTTPServer(("127.0.0.1", 0), FakeService)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    yield f"http://127.0.0.1:{server.server_port}"
    server.shutdown()


def test_client_round_trip(service):
    namer = HttpSemanticNamer(service, token="t0ken", timeout=5)
    out = namer.suggest(REQ)
    assert out == {"obj_0001": "thing_0", "col_0001": "thing_1", "col_0002": "thing_2", "tbl_0002": "thing_3", "col_0003": "thing_4"}
    sent = FakeService.received[0]
    assert sent["path"] == "/v1/names" and sent["auth"] == "Bearer t0ken"
    assert sent["body"]["entities"][0] == {"ref": "obj_0001", "kind": "table", "name": "Customers"}
    assert namer.check() >= 0


@pytest.mark.parametrize(
    "mode, code",
    [("error", "service_error"), ("not_json", "bad_response"), ("huge", "bad_response")],
)
def test_client_failures_are_clean(service, mode, code):
    FakeService.mode = mode
    with pytest.raises(SemanticNamingError) as exc:
        HttpSemanticNamer(service, timeout=5).suggest(REQ)
    assert exc.value.code == code
    assert "Customers" not in exc.value.message


def test_redirects_are_not_followed(service):
    FakeService.mode = "redirect"
    with pytest.raises(SemanticNamingError) as exc:
        HttpSemanticNamer(service, timeout=5).check()
    assert exc.value.code == "service_error"


def test_unhealthy_and_unreachable():
    with pytest.raises(SemanticNamingError) as exc:
        HttpSemanticNamer("http://127.0.0.1:9", timeout=2).check()
    assert exc.value.code == "unreachable"


def test_unhealthy_service(service):
    FakeService.mode = "unhealthy"
    with pytest.raises(SemanticNamingError) as exc:
        HttpSemanticNamer(service, timeout=5).check()
    assert exc.value.code == "unhealthy"


# ------------------------------------------------------------------ CLI
def test_cli_semantic_check(monkeypatch, capsys, service):
    from app.cli import main as cli

    monkeypatch.setenv("SQLANON_ENV", "development")
    assert cli(["semantic-check"]) == 0
    assert "not available (not_implemented)" in capsys.readouterr().out
    monkeypatch.setenv("SEMANTIC_NAMING_ENABLED", "true")
    monkeypatch.setenv("SEMANTIC_NAMING_URL", service)
    assert cli(["semantic-check"]) == 0
    assert "Service is healthy" in capsys.readouterr().out
    monkeypatch.setenv("SEMANTIC_NAMING_URL", "http://127.0.0.1:9")
    assert cli(["semantic-check"]) == 2
