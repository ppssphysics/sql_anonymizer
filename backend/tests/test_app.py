import io
import json
import logging
import re

import pytest

from app import create_app
from config import Config, ConfigError

SQL = "SELECT c.CustomerName FROM dbo.Customers c WHERE c.Region = 'EMEA' -- secret comment"


@pytest.fixture()
def app():
    cfg = Config(SECRET_KEY="test-key", MAX_CONTENT_LENGTH=64 * 1024)
    a = create_app(cfg)
    a.config["TESTING"] = True
    return a


@pytest.fixture()
def client(app):
    return app.test_client()


def csrf(client, path="/"):
    html = client.get(path).get_data(as_text=True)
    return re.search(r'name="csrf_token" value="([^"]+)"', html).group(1)


def post_anonymize(client, sql=SQL, **extra):
    data = {"csrf_token": csrf(client), "sql": sql, "anonymize_aliases": "on", **extra}
    return client.post("/", data=data, content_type="multipart/form-data")


def job_ids(html):
    return re.findall(r"/jobs/([0-9a-f-]{36})/", html)


def test_refuses_to_start_without_secret_key_in_production():
    with pytest.raises(ConfigError):
        Config.from_env({"SQLANON_ENV": "production"})
    assert Config.from_env({"SQLANON_ENV": "development"}).SECRET_KEY  # dev: random key


def test_config_from_env():
    c = Config.from_env({"SECRET_KEY": "x", "ALLOWLIST": "dbo, Common", "ANONYMIZE_NUMBERS": "true",
                         "PORT": "9000", "MAX_JOBS_PER_SESSION": "3"})
    assert c.ALLOWLIST == ("dbo", "Common") and c.ANONYMIZE_NUMBERS and c.PORT == 9000
    assert c.HOST == "127.0.0.1"


def test_pages_render_with_security_headers(client):
    for path in ("/", "/deanonymize"):
        r = client.get(path)
        assert r.status_code == 200
        assert "script-src 'self'" in r.headers["Content-Security-Policy"]
        assert r.headers["Cache-Control"] == "no-store"
    assert b"Comments are removed" in client.get("/").data


def test_sql_input_is_collapsible(client):
    html = client.get("/").get_data(as_text=True)
    assert '<details class="sql-input" open>' in html  # empty form: expanded
    html = post_anonymize(client).get_data(as_text=True)
    assert '<details class="sql-input" >' in html  # result shown: collapsed, content kept
    assert "(1 line)" in html and "dbo.Customers c WHERE" in html


def test_anonymize_and_deanonymize_happy_path(client):
    r = post_anonymize(client)
    html = r.get_data(as_text=True)
    assert r.status_code == 200
    assert "Leak check passed" in html
    assert "SELECT a_0001.col_0001 FROM dbo.obj_0001 a_0001 WHERE a_0001.col_0002 = &#39;str_0001&#39;" in html
    assert "Confidential: keep internal, never send to the AI" in html
    assert "Copy with AI instructions" in html
    (job_id,) = set(job_ids(html))

    # download the anonymized SQL
    d = client.get(f"/jobs/{job_id}/anonymized.sql")
    assert d.status_code == 200 and "attachment" in d.headers["Content-Disposition"]
    assert d.data.decode() == "SELECT a_0001.col_0001 FROM dbo.obj_0001 a_0001 WHERE a_0001.col_0002 = 'str_0001'"

    # restore an "AI answer" using the session job
    ai = "SELECT x.col_0001\nFROM dbo.obj_0001 AS x\nWHERE x.col_0002 = 'str_0001';"
    r2 = client.post("/deanonymize", data={"csrf_token": csrf(client, "/deanonymize"), "sql": ai,
                                           "mapping_job": job_id}, content_type="multipart/form-data")
    html2 = r2.get_data(as_text=True)
    assert r2.status_code == 200
    assert "SELECT x.CustomerName\nFROM dbo.Customers AS x\nWHERE x.Region = &#39;EMEA&#39;;" in html2
    assert "<code>x</code>" in html2  # new alias reported
    restore_id = [j for j in job_ids(html2) if j != job_id][0]
    d2 = client.get(f"/jobs/{restore_id}/restored.sql")
    assert d2.data.decode() == "SELECT x.CustomerName\nFROM dbo.Customers AS x\nWHERE x.Region = 'EMEA';"


def test_file_upload_utf16_shows_encoding(client):
    data = {"csrf_token": csrf(client), "anonymize_aliases": "on",
            "sql_file": (io.BytesIO(b"\xff\xfe" + "SELECT Größe FROM t\r\n".encode("utf-16-le")), "x.sql")}
    html = client.post("/", data=data, content_type="multipart/form-data").get_data(as_text=True)
    assert "UTF-16 LE (BOM)" in html
    # the decoded upload is shown in the T-SQL script textarea
    assert re.search(r'<textarea id="sql" name="sql"[^>]*>SELECT Größe FROM t\r?\n</textarea>', html)
    (job_id,) = set(job_ids(html))
    # restored file is written back in the source encoding (UTF-16 LE with BOM)
    ai = "SELECT col_0001 FROM obj_0001\n"
    html2 = client.post("/deanonymize", data={"csrf_token": csrf(client), "sql": ai, "mapping_job": job_id},
                        content_type="multipart/form-data").get_data(as_text=True)
    rid = [j for j in job_ids(html2) if j != job_id][0]
    body = client.get(f"/jobs/{rid}/restored.sql").data
    assert body == b"\xff\xfe" + "SELECT Größe FROM t\r\n".encode("utf-16-le")


def test_mapping_json_download_and_reupload(client, app):
    html = post_anonymize(client).get_data(as_text=True)
    (job_id,) = set(job_ids(html))
    m = client.get(f"/jobs/{job_id}/mapping.json")
    assert m.status_code == 200
    assert re.match(r'attachment; filename="mapping_[0-9a-f]{8}_\d{8}-\d{4}\.json"', m.headers["Content-Disposition"])
    data = json.loads(m.data)
    assert data["format"] == "sqlanon-mapping"

    # a fresh browser session (no session jobs) restores with the uploaded JSON
    other = app.test_client()
    r = other.post("/deanonymize", data={
        "csrf_token": csrf(other, "/deanonymize"), "sql": "SELECT col_0001 FROM obj_0001",
        "mapping_file": (io.BytesIO(m.data), "map.json")}, content_type="multipart/form-data")
    assert "SELECT CustomerName FROM Customers" in r.get_data(as_text=True)
    # ... but cannot download the other session's jobs
    assert other.get(f"/jobs/{job_id}/mapping.json").status_code == 404


def test_invalid_mapping_upload_rejected(client):
    r = client.post("/deanonymize", data={
        "csrf_token": csrf(client, "/deanonymize"), "sql": "SELECT 1",
        "mapping_file": (io.BytesIO(b'{"format": "nope"}'), "map.json")}, content_type="multipart/form-data")
    assert "Invalid mapping file" in r.get_data(as_text=True)


def test_extend_existing_mapping_from_session(client):
    html = post_anonymize(client).get_data(as_text=True)
    (job_id,) = set(job_ids(html))
    html2 = post_anonymize(client, sql="SELECT Email FROM dbo.Customers", extend_job=job_id).get_data(as_text=True)
    assert "SELECT col_0003 FROM dbo.obj_0001" in html2


def test_session_job_listing(client):
    post_anonymize(client, sql="SELECT a FROM first_table")
    post_anonymize(client, sql="SELECT b FROM second_table")
    html = client.get("/deanonymize").get_data(as_text=True)
    assert "SELECT a FROM first_table" in html and "SELECT b FROM second_table" in html
    # the cookie holds only job ids (and the CSRF token), never SQL or mappings
    with client.session_transaction() as s:
        assert set(s.keys()) <= {"jobs", "csrf", "_permanent"}
        assert all(re.fullmatch(r"[0-9a-f-]{36}", j) for j in s["jobs"])


def test_job_cap_per_session():
    a = create_app(Config(SECRET_KEY="k", MAX_JOBS_PER_SESSION=2))
    c = a.test_client()
    for i in range(3):
        post_anonymize(c, sql=f"SELECT x FROM t{i}")
    with c.session_transaction() as s:
        assert len(s["jobs"]) == 2
    assert len(a.extensions["job_store"]) == 2


def test_leak_blocked_output(client, monkeypatch):
    import app as app_module
    from sqlanon.leakcheck import LeakFinding, LeakReport

    real = app_module.anonymize

    def leaky(*args, **kwargs):
        res = real(*args, **kwargs)
        res.leak_report = LeakReport(ok=False, findings=[LeakFinding(1, 8, "col_0001", "CustomerName", "exact")])
        return res

    monkeypatch.setattr(app_module, "anonymize", leaky)
    html = post_anonymize(client).get_data(as_text=True)
    assert "Leak check FAILED" in html
    assert 'id="anon-sql"' not in html and "Copy with AI instructions" not in html
    (job_id,) = set(job_ids(html))  # only the mapping link remains
    assert client.get(f"/jobs/{job_id}/anonymized.sql").status_code == 403


def test_oversized_upload_rejected(client):
    token = csrf(client)
    big = "SELECT 1;\n" * 10000  # > 64 KB limit in the fixture config
    r = client.post("/", data={"csrf_token": token, "sql": big}, content_type="multipart/form-data")
    assert r.status_code == 413
    assert "too large" in r.get_data(as_text=True)


def test_csrf_rejected(client):
    client.get("/")
    r = client.post("/", data={"csrf_token": "wrong", "sql": SQL}, content_type="multipart/form-data")
    assert r.status_code == 400
    r = client.post("/deanonymize", data={"sql": SQL}, content_type="multipart/form-data")
    assert r.status_code == 400


def test_user_errors_are_shown(client):
    assert "Unterminated string literal" in post_anonymize(client, sql="SELECT 'oops").get_data(as_text=True)
    assert "placeholder-like name" in post_anonymize(client, sql="SELECT tbl_0001").get_data(as_text=True)
    assert "Paste a T-SQL script" in post_anonymize(client, sql="  ").get_data(as_text=True)
    r = client.post("/deanonymize", data={"csrf_token": csrf(client), "sql": "SELECT 1"},
                    content_type="multipart/form-data")
    assert "Choose a job from this session" in r.get_data(as_text=True)


def test_sql_is_autoescaped(client):
    html = post_anonymize(client, sql="SELECT '<script>alert(1)</script>' AS x").get_data(as_text=True)
    assert "<script>alert(1)</script>" not in html


def test_logs_contain_no_sql(client, caplog):
    caplog.set_level(logging.DEBUG)
    post_anonymize(client)
    client.post("/deanonymize", data={"csrf_token": csrf(client), "sql": "SELECT col_0001"},
                content_type="multipart/form-data")
    text = "\n".join(r.getMessage() for r in caplog.records)
    assert "POST / 200" in text
    for secret in ("CustomerName", "Customers", "EMEA", "secret comment", "col_0001"):
        assert secret not in text
