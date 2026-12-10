"""API tests (FastAPI TestClient). Ported one-for-one from the Flask app tests, plus new cases."""

from __future__ import annotations

import json
import logging
import re
from concurrent.futures import ThreadPoolExecutor

import pytest
from fastapi.testclient import TestClient

from conftest import add_user, logged_in_client, login

from app.config import Config, ConfigError
from app.main import create_app

SQL = "SELECT c.CustomerName FROM dbo.Customers c WHERE c.Region = 'EMEA' -- secret comment"
ANON = "SELECT a_0001.col_0001 FROM dbo.obj_0001 a_0001 WHERE a_0001.col_0002 = 'str_0001'"


def make_client(**cfg) -> TestClient:
    """A client logged in as a regular user. https base URL: the session cookie is Secure in
    production mode, as deployed."""
    cfg.setdefault("MAX_CONTENT_LENGTH", 64 * 1024)
    return logged_in_client(**cfg)


@pytest.fixture()
def client() -> TestClient:
    return make_client()


def csrf(client: TestClient) -> dict[str, str]:
    return {"X-CSRF-Token": client.get("/api/session").json()["csrf_token"]}


def post_anonymize(client: TestClient, sql: str = SQL, files=None, **fields):
    data = {"sql": sql, "anonymize_aliases": "true", **fields}
    return client.post("/api/anonymize", data=data, files=files, headers=csrf(client))


def post_deanonymize(client: TestClient, sql: str, files=None, **fields):
    return client.post("/api/deanonymize", data={"sql": sql, **fields}, files=files, headers=csrf(client))


# ------------------------------------------------------------------ configuration
def test_refuses_to_start_without_secret_key_in_production():
    with pytest.raises(ConfigError):
        Config.from_env({"SQLANON_ENV": "production"})
    with pytest.raises(ConfigError):
        create_app(Config(ENV="production"))
    assert Config.from_env({"SQLANON_ENV": "development"}).SECRET_KEY  # dev: random key


LONG_KEY = "k" * 40


def test_refuses_a_short_secret_key_in_production():
    with pytest.raises(ConfigError, match="SECRET_KEY is too short") as exc:
        Config.from_env({"SECRET_KEY": "changeme", "DATABASE_URL": "postgresql+psycopg://u:p@db/x"})
    assert "changeme" not in str(exc.value)
    assert Config.from_env({"SECRET_KEY": "short", "SQLANON_ENV": "development"}).SECRET_KEY == "short"


def test_refuses_to_start_without_database_or_encryption_key_in_production():
    with pytest.raises(ConfigError, match="DATABASE_URL"):
        Config.from_env({"SECRET_KEY": LONG_KEY})
    with pytest.raises(ConfigError, match="DATA_ENCRYPTION_KEY is not set"):
        Config.from_env({"SECRET_KEY": LONG_KEY, "DATABASE_URL": "postgresql+psycopg://u:p@db/x"})
    # job details are always encrypted: the key is needed even when mappings are not stored
    with pytest.raises(ConfigError, match="DATA_ENCRYPTION_KEY is not set"):
        Config.from_env({"SECRET_KEY": LONG_KEY, "DATABASE_URL": "postgresql+psycopg://u:p@db/x",
                         "STORE_MAPPINGS": "false"})
    with pytest.raises(ConfigError, match="key #1 is not a valid Fernet key") as exc:
        Config.from_env({"SECRET_KEY": LONG_KEY, "DATABASE_URL": "postgresql+psycopg://u:p@db/x",
                         "DATA_ENCRYPTION_KEY": "not-a-real-key"})
    assert "not-a-real-key" not in str(exc.value)



def test_config_from_env():
    c = Config.from_env({"SECRET_KEY": "x", "ALLOWLIST": "dbo, Common", "ANONYMIZE_NUMBERS": "true",
                         "JOB_RETENTION_DAYS": "3", "SESSION_COOKIE_SECURE": "false",
                         "SQLANON_ENV": "development"})
    assert c.ALLOWLIST == ("dbo", "Common") and c.ANONYMIZE_NUMBERS and c.JOB_RETENTION_DAYS == 3
    assert c.cookie_secure is False
    assert Config(SECRET_KEY=LONG_KEY).cookie_secure is True  # production default
    assert c.DATABASE_URL.startswith("sqlite")  # development default
    assert Config(SECRET_KEY="x", ENV="development").cookie_secure is False
    with pytest.raises(ConfigError, match="MAX_CONTENT_LENGTH"):
        Config.from_env({"SECRET_KEY": "x", "MAX_CONTENT_LENGTH": "ten", "SQLANON_ENV": "development"})


# ------------------------------------------------------------------ basics
def test_health_session_and_config(client):
    assert client.get("/api/healthz").json() == {"status": "ok"}
    s = client.get("/api/session").json()
    assert s["authenticated"] is True and s["user"]["username"] == "alice" and len(s["csrf_token"]) > 20
    assert client.get("/api/session").json()["csrf_token"] == s["csrf_token"]  # stable per session
    c = client.get("/api/config").json()
    assert c["allowlist"][0] == "dbo" and c["max_upload_bytes"] == 64 * 1024
    assert "placeholder" in c["ai_instructions"]


def test_security_headers_and_cookie_flags():
    from conftest import add_user, make_test_app

    app = make_test_app()
    add_user(app)
    client = TestClient(app, base_url="https://testserver")
    r = client.get("/api/session")
    assert r.headers["cache-control"] == "no-store"
    assert r.headers["x-content-type-options"] == "nosniff"
    assert r.headers["x-frame-options"] == "DENY"
    assert "default-src 'none'" in r.headers["content-security-policy"]
    cookie = r.headers["set-cookie"].lower()
    assert "httponly" in cookie and "samesite=strict" in cookie and "secure" in cookie


def test_unknown_route_uses_error_shape(client):
    r = client.get("/api/nope")
    assert r.status_code == 404 and r.json()["error"]["code"] == "not_found"


def test_docs_disabled_in_production_enabled_in_development(client):
    assert client.get("/api/docs").status_code == 404
    assert client.get("/api/openapi.json").status_code == 404
    dev = make_client(ENV="development")
    assert dev.get("/api/openapi.json").status_code == 200


# ------------------------------------------------------------------ happy path
def test_anonymize_and_deanonymize_happy_path(client):
    r = post_anonymize(client)
    assert r.status_code == 200
    body = r.json()
    assert body["leak_report"] == {"ok": True, "findings": []}
    assert body["anonymized_sql"] == ANON
    assert body["prompt_text"].startswith("You are optimizing") and ANON in body["prompt_text"]
    assert body["encoding"] == "pasted text" and body["source_text"] == SQL
    assert body["stats"]["placeholders_by_prefix"] == {"a": 1, "col": 2, "obj": 1, "str": 1}
    assert {"word": "dbo", "reason": "allowlist", "count": 1} in body["kept_words"]
    assert body["mapping_entries"][0]["placeholder"] == "a_0001"
    assert body["mapping_filename"].startswith("mapping_")
    job_id = body["job_id"]

    d = client.get(f"/api/jobs/{job_id}/anonymized.sql")
    assert d.status_code == 200 and "attachment" in d.headers["content-disposition"]
    assert d.content.decode() == ANON

    ai = "SELECT x.col_0001\nFROM dbo.obj_0001 AS x\nWHERE x.col_0002 = 'str_0001';"
    r2 = post_deanonymize(client, ai, mapping_job=job_id)
    assert r2.status_code == 200
    restored = r2.json()
    assert restored["restored_sql"] == "SELECT x.CustomerName\nFROM dbo.Customers AS x\nWHERE x.Region = 'EMEA';"
    assert restored["report"]["unknown_identifiers"] == ["x"]
    assert restored["report"]["near_misses"] == []
    d2 = client.get(f"/api/jobs/{restored['job_id']}/restored.sql")
    assert d2.content.decode() == restored["restored_sql"]


def test_pasted_crlf_is_normalized(client):
    body = post_anonymize(client, sql="SELECT a\r\nFROM t").json()
    assert body["anonymized_sql"] == "SELECT col_0001\nFROM obj_0001"


def test_options_are_applied(client):
    body = post_anonymize(client, sql="SELECT o.Id, 42 FROM Common.Orders o", anonymize_numbers="true",
                          anonymize_aliases="false", extra_allowlist="Common").json()
    assert body["anonymized_sql"] == "SELECT o.col_0001, num_0001 FROM Common.obj_0001 o"


def test_file_upload_utf16_shows_encoding_and_restores_in_source_encoding(client):
    raw = b"\xff\xfe" + "SELECT Größe FROM t\r\n".encode("utf-16-le")
    r = post_anonymize(client, sql="", files={"sql_file": ("x.sql", raw, "application/sql")})
    body = r.json()
    assert body["encoding"] == "UTF-16 LE (BOM)"
    assert body["source_text"] == "SELECT Größe FROM t\r\n"  # decoded upload, for the script box
    r2 = post_deanonymize(client, "SELECT col_0001 FROM obj_0001\n", mapping_job=body["job_id"])
    rid = r2.json()["job_id"]
    assert client.get(f"/api/jobs/{rid}/restored.sql").content == raw


def test_wrong_file_type_rejected(client):
    r = post_anonymize(client, sql="", files={"sql_file": ("x.exe", b"SELECT 1", "application/octet-stream")})
    assert r.status_code == 400 and r.json()["error"]["code"] == "bad_file_type"


def test_mapping_json_download_and_reupload(client):
    job_id = post_anonymize(client).json()["job_id"]
    m = client.get(f"/api/jobs/{job_id}/mapping.json")
    assert m.status_code == 200
    assert re.match(r'attachment; filename="mapping_[0-9a-f]{8}_\d{8}-\d{4}\.json"', m.headers["content-disposition"])
    assert json.loads(m.content)["format"] == "sqlanon-mapping"

    # another user (another browser) restores with the uploaded JSON...
    other = logged_in_client(client.app, username="bob")
    r = post_deanonymize(other, "SELECT col_0001 FROM obj_0001",
                         files={"mapping_file": ("map.json", m.content, "application/json")})
    assert r.json()["restored_sql"] == "SELECT CustomerName FROM Customers"
    # ...but cannot download the first session's jobs
    assert other.get(f"/api/jobs/{job_id}/mapping.json").status_code == 404


def test_invalid_mapping_upload_rejected(client):
    r = post_deanonymize(client, "SELECT 1", files={"mapping_file": ("map.json", b'{"format": "nope"}', "application/json")})
    assert r.status_code == 400
    err = r.json()["error"]
    assert err["code"] == "invalid_mapping" and "Invalid mapping file" in err["message"]


def test_extend_existing_mapping_from_session(client):
    job_id = post_anonymize(client).json()["job_id"]
    body = post_anonymize(client, sql="SELECT Email FROM dbo.Customers", extend_job=job_id).json()
    assert body["anonymized_sql"] == "SELECT col_0003 FROM dbo.obj_0001"


def test_session_job_listing(client):
    post_anonymize(client, sql="SELECT a FROM first_table")
    post_anonymize(client, sql="SELECT b FROM second_table")
    listing = client.get("/api/jobs?kind=anonymize").json()
    assert [j["label"] for j in listing["items"]] == ["SELECT b FROM second_table", "SELECT a FROM first_table"]
    assert listing["page"] == 1 and listing["pages"] == 1
    assert client.get("/api/jobs?kind=restore").json()["items"] == []


def test_session_cookie_holds_only_the_user_id_and_csrf_token():
    import base64

    from itsdangerous import TimestampSigner

    c = make_client()
    post_anonymize(c)
    raw = c.cookies.get("sqlanon_session")
    payload = TimestampSigner(c.app.state.config.SECRET_KEY).unsign(raw)
    data = json.loads(base64.b64decode(payload))
    assert set(data) == {"csrf", "user_id", "seen"}  # no SQL, no mapping, no job list
    assert re.fullmatch(r"[0-9a-f-]{36}", data["user_id"])


# ------------------------------------------------------------------ blocking and limits
def test_leak_blocked_output(client, monkeypatch):
    import app.routers.anonymize as route_module
    from sqlanon.leakcheck import LeakFinding, LeakReport

    real = route_module.anonymize

    def leaky(*args, **kwargs):
        res = real(*args, **kwargs)
        res.leak_report = LeakReport(ok=False, findings=[LeakFinding(1, 8, "col_0001", "CustomerName", "exact")])
        return res

    monkeypatch.setattr(route_module, "anonymize", leaky)
    body = post_anonymize(client).json()
    assert body["leak_report"]["ok"] is False
    assert body["leak_report"]["findings"][0]["placeholder"] == "col_0001"
    assert body["anonymized_sql"] is None and body["prompt_text"] is None
    r = client.get(f"/api/jobs/{body['job_id']}/anonymized.sql")
    assert r.status_code == 403 and r.json()["error"]["code"] == "leak_blocked"
    assert client.get(f"/api/jobs/{body['job_id']}/mapping.json").status_code == 200


def test_oversized_upload_rejected_with_content_length(client):
    big = "SELECT 1;\n" * 10000  # > 64 KB limit in the test config
    r = post_anonymize(client, sql=big)
    assert r.status_code == 413
    err = r.json()["error"]
    assert err["code"] == "too_large" and "too large" in err["message"]


def test_oversized_upload_rejected_without_content_length(client):
    headers = {**csrf(client), "Content-Type": "application/x-www-form-urlencoded"}

    def chunks():
        yield b"sql="
        for _ in range(100):
            yield b"SELECT+1%3B" * 100  # ~110 KB in total, streamed without Content-Length

    r = client.post("/api/anonymize", content=chunks(), headers=headers)
    assert r.status_code == 413 and r.json()["error"]["code"] == "too_large"


def test_large_pasted_text_under_the_limit_is_accepted():
    # Starlette caps text fields at 1 MB by default; our limit (10 MB) must apply instead.
    c = make_client(MAX_CONTENT_LENGTH=10 * 1024 * 1024)
    sql = "SELECT '" + "x" * 1_150_000 + "' AS big FROM t"  # ~1.1 MB but few tokens (fast)
    r = post_anonymize(c, sql=sql)
    assert r.status_code == 200, r.json()
    assert r.json()["stats"]["original_chars"] == len(sql)


def test_csrf_rejected(client):
    client.get("/api/session")
    r = client.post("/api/anonymize", data={"sql": SQL}, headers={"X-CSRF-Token": "wrong"})
    assert r.status_code == 403 and r.json()["error"]["code"] == "csrf_failed"
    r = client.post("/api/deanonymize", data={"sql": SQL})
    assert r.status_code == 403


def test_user_errors_carry_code_line_and_column(client):
    err = post_anonymize(client, sql="SELECT\n  'oops").json()["error"]
    assert err["code"] == "sql_lex_error" and (err["line"], err["col"]) == (2, 3)
    assert "Unterminated string literal" in err["message"]
    err = post_anonymize(client, sql="SELECT tbl_0001").json()["error"]
    assert err["code"] == "placeholder_collision" and err["line"] == 1
    err = post_anonymize(client, sql="SELECT 0x1FSecret").json()["error"]
    assert err["code"] == "adjacent_tokens"
    err = post_anonymize(client, sql="  ").json()["error"]
    assert err["code"] == "empty_input" and "Paste a T-SQL script" in err["message"]
    err = post_deanonymize(client, "SELECT 1").json()["error"]
    assert err["code"] == "mapping_required"
    r = post_deanonymize(client, "SELECT 1", mapping_job="00000000-0000-0000-0000-000000000000")
    assert r.status_code == 404 and r.json()["error"]["code"] == "not_found"
    r = post_deanonymize(client, "SELECT 1", mapping_job="not-a-uuid")
    assert r.status_code == 404


def test_validation_errors_do_not_echo_input(client):
    r = post_anonymize(client, anonymize_numbers="SELECT SecretColumnName")
    assert r.status_code == 400
    assert r.json()["error"]["code"] == "invalid_request"
    assert "SecretColumnName" not in r.text and "anonymize_numbers" in r.text
    r = client.get("/api/jobs?page=SecretPage")
    assert r.status_code == 400 and "SecretPage" not in r.text


def test_unexpected_errors_return_generic_500_and_log_class_only(client, monkeypatch, caplog):
    import app.routers.anonymize as route_module

    def boom(*args, **kwargs):
        raise RuntimeError("Customers table secret detail")

    monkeypatch.setattr(route_module, "anonymize", boom)
    caplog.set_level(logging.INFO)
    r = post_anonymize(client)
    assert r.status_code == 500
    assert r.json() == {"error": {"code": "internal_error", "message": "Unexpected error."}}
    assert r.headers["cache-control"] == "no-store"
    logs = "\n".join(rec.getMessage() for rec in caplog.records)
    assert "RuntimeError" in logs and "secret detail" not in logs and "Customers" not in logs


def test_untrusted_sql_is_returned_as_json_text_only(client):
    r = post_anonymize(client, sql="SELECT '<script>alert(1)</script>' AS x")
    assert r.headers["content-type"].startswith("application/json")
    assert "<script>" not in r.json()["anonymized_sql"]


def test_logs_contain_no_sql(client, caplog):
    caplog.set_level(logging.DEBUG)
    job_id = post_anonymize(client).json()["job_id"]
    post_deanonymize(client, "SELECT col_0001", mapping_job=job_id)
    client.get("/api/jobs?kind=anonymize&page=1")
    # server-side loggers only: httpx is the test client's own logger, not part of the API
    text = "\n".join(rec.getMessage() for rec in caplog.records if not rec.name.startswith("httpx"))
    assert "POST /api/anonymize 200" in text
    assert "kind=anonymize" not in text  # no query strings
    for secret in ("CustomerName", "Customers", "EMEA", "secret comment", "col_0001"):
        assert secret not in text


def test_concurrent_requests_share_the_store_safely(tmp_path):
    # File-based SQLite: one connection per thread (the in-memory test database shares a single
    # connection, which is not safe across threads; production uses PostgreSQL with a pool).
    from conftest import make_test_app

    app = make_test_app(DATABASE_URL=f"sqlite+pysqlite:///{tmp_path / 'c.sqlite3'}")

    for i in range(24):
        add_user(app, f"user{i}")

    def work(i: int) -> tuple[int, str, str]:
        c = TestClient(app, base_url="https://testserver")
        assert login(c, f"user{i}").status_code == 200
        r = post_anonymize(c, sql=f"SELECT Col{i} FROM Table{i}")
        job_id = r.json()["job_id"]
        back = post_deanonymize(c, "SELECT col_0001 FROM obj_0001", mapping_job=job_id)
        return r.status_code, job_id, back.json()["restored_sql"]

    with ThreadPoolExecutor(max_workers=8) as pool:
        results = list(pool.map(work, range(24)))
    assert all(status == 200 for status, _, _ in results)
    assert [restored for _, _, restored in results] == [f"SELECT Col{i} FROM Table{i}" for i in range(24)]
    assert len({job_id for _, job_id, _ in results}) == 24
