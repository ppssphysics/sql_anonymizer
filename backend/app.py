"""Flask front end: a thin layer over the ``sqlanon`` core.

Run (production):  waitress-serve --host 127.0.0.1 --port 8080 --call app:create_app
Run (local dev):   SQLANON_ENV=development python app.py
"""

from __future__ import annotations

import hmac
import logging
import secrets
import time
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

from flask import Flask, Response, abort, g, render_template, request, session
from werkzeug.exceptions import HTTPException, RequestEntityTooLarge

from config import Config
from session_store import Job, JobStore
from sqlanon import (
    AdjacentTokenError,
    AnonymizeOptions,
    DecodeError,
    Mapping,
    MappingError,
    PlaceholderCollisionError,
    SqlLexError,
    anonymize,
    deanonymize,
    decode_sql_bytes,
    with_instructions,
)
from sqlanon.prompt import AI_INSTRUCTIONS

ALLOWED_EXTENSIONS = (".sql", ".txt")
MAPPING_EXTENSIONS = (".json",)

access_log = logging.getLogger("sqlanon.access")
error_log = logging.getLogger("sqlanon.error")


class UserError(ValueError):
    """An error whose message is safe and useful to show to the user."""


@dataclass
class SqlInput:
    text: str
    encoding: str
    codec: str | None


# ---------------------------------------------------------------- helpers
def _cfg() -> Config:
    from flask import current_app

    return current_app.extensions["sqlanon_config"]


def _store() -> JobStore:
    from flask import current_app

    return current_app.extensions["job_store"]


def _session_jobs() -> list[str]:
    ids = session.get("jobs", [])
    return [i for i in ids if isinstance(i, str)] if isinstance(ids, list) else []


def _csrf_token() -> str:
    tok = session.get("csrf")
    if not isinstance(tok, str):
        tok = secrets.token_urlsafe(32)
        session["csrf"] = tok
    return tok


def _read_sql(text_field: str, file_field: str) -> SqlInput:
    f = request.files.get(file_field)
    if f is not None and f.filename:
        if not f.filename.lower().endswith(ALLOWED_EXTENSIONS):
            raise UserError("Please upload a .sql or .txt file.")
        try:
            decoded = decode_sql_bytes(f.read())
        except DecodeError as exc:
            raise UserError(str(exc)) from None
        return SqlInput(decoded.text, decoded.encoding, decoded.codec)
    # Browsers submit textarea content with CRLF line breaks: normalize them.
    text = request.form.get(text_field, "").replace("\r\n", "\n")
    return SqlInput(text, "pasted text", None)


def _read_mapping(job_field: str, file_field: str, required: bool) -> Mapping | None:
    f = request.files.get(file_field)
    if f is not None and f.filename:
        if not f.filename.lower().endswith(MAPPING_EXTENSIONS):
            raise UserError("The mapping must be a .json file produced by this tool.")
        try:
            return Mapping.from_json(f.read())
        except MappingError as exc:
            raise UserError(f"Invalid mapping file: {exc}") from None
    job_id = request.form.get(job_field, "")
    if job_id:
        job = _store().get(_session_jobs(), job_id)
        if job is None or job.mapping is None:
            raise UserError("That session job has expired or does not exist. Upload the JSON mapping instead.")
        return job.mapping
    if required:
        raise UserError("Choose a job from this session or upload a mapping JSON file.")
    return None


def _label(sql: str) -> str:
    first = next((ln.strip() for ln in sql.splitlines() if ln.strip()), "(empty)")
    return first[:70] + ("…" if len(first) > 70 else "")


def _remember(job: Job) -> None:
    session["jobs"] = _store().add(_session_jobs(), job)


def _attachment(body: bytes, filename: str, mimetype: str) -> Response:
    resp = Response(body, mimetype=mimetype)
    resp.headers["Content-Disposition"] = f'attachment; filename="{filename}"'
    return resp


def _job_or_404(job_id: str, kind: str) -> Job:
    job = _store().get(_session_jobs(), job_id)
    if job is None or job.kind != kind:
        abort(404)
    return job


def _fmt_time(ts: float) -> str:
    return datetime.fromtimestamp(ts, tz=timezone.utc).astimezone().strftime("%H:%M:%S")


# ---------------------------------------------------------------- factory
def create_app(config: Config | None = None) -> Flask:
    cfg = config if config is not None else Config.from_env()
    cfg.validate()

    app = Flask(__name__)
    app.config.update(
        SECRET_KEY=cfg.SECRET_KEY,
        MAX_CONTENT_LENGTH=cfg.MAX_CONTENT_LENGTH,
        SESSION_COOKIE_HTTPONLY=True,
        SESSION_COOKIE_SAMESITE="Strict",
        PERMANENT_SESSION_LIFETIME=timedelta(hours=cfg.SESSION_TTL_HOURS),
    )
    app.extensions["sqlanon_config"] = cfg
    app.extensions["job_store"] = JobStore(
        ttl_seconds=cfg.SESSION_TTL_HOURS * 3600, max_jobs_per_session=cfg.MAX_JOBS_PER_SESSION
    )
    _configure_logging()
    app.jinja_env.globals.update(csrf_token=_csrf_token, fmt_time=_fmt_time)

    @app.before_request
    def _before() -> None:
        g.t0 = time.perf_counter()
        session.permanent = True
        if request.method == "POST":
            sent = request.form.get("csrf_token", "")
            expected = session.get("csrf")
            if not isinstance(expected, str) or not hmac.compare_digest(sent, expected):
                abort(400, description="Invalid or missing CSRF token. Reload the page and try again.")

    @app.after_request
    def _after(resp: Response) -> Response:
        resp.headers["Content-Security-Policy"] = (
            "default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data:; "
            "form-action 'self'; frame-ancestors 'none'; base-uri 'none'"
        )
        resp.headers["X-Content-Type-Options"] = "nosniff"
        resp.headers["X-Frame-Options"] = "DENY"
        resp.headers["Referrer-Policy"] = "no-referrer"
        if not request.path.startswith("/static/"):
            resp.headers["Cache-Control"] = "no-store"
        ms = (time.perf_counter() - g.get("t0", time.perf_counter())) * 1000
        # method, path, status and timing only: never bodies, query strings or SQL
        access_log.info("%s %s %s %.1fms", request.method, request.path, resp.status_code, ms)
        return resp

    @app.errorhandler(RequestEntityTooLarge)
    def _too_large(_exc: RequestEntityTooLarge):  # type: ignore[no-untyped-def]
        mb = cfg.MAX_CONTENT_LENGTH / (1024 * 1024)
        return render_template("error.html", status=413,
                               message=f"The upload is too large (limit {mb:.0f} MB)."), 413

    @app.errorhandler(HTTPException)
    def _http_error(exc: HTTPException):  # type: ignore[no-untyped-def]
        return render_template("error.html", status=exc.code, message=exc.description), exc.code

    @app.errorhandler(Exception)
    def _unexpected(exc: Exception):  # type: ignore[no-untyped-def]
        # Log the exception type only: messages/tracebacks could contain SQL.
        error_log.error("Unhandled %s on %s %s", type(exc).__name__, request.method, request.path)
        return render_template("error.html", status=500, message="Unexpected error."), 500

    # ------------------------------------------------------------ pages
    @app.get("/")
    def anonymize_page() -> str:
        return _render_anonymize()

    @app.post("/")
    def anonymize_post() -> str:
        form = request.form
        try:
            src = _read_sql("sql", "sql_file")
            if not src.text.strip():
                raise UserError("Paste a T-SQL script or upload a .sql file.")
            existing = _read_mapping("extend_job", "extend_file", required=False)
            extra = [a.strip() for a in form.get("extra_allowlist", "").split(",") if a.strip()]
            opts = AnonymizeOptions(
                anonymize_numbers=form.get("anonymize_numbers") == "on",
                anonymize_aliases=form.get("anonymize_aliases") == "on",
                allowlist=tuple(cfg.ALLOWLIST) + tuple(extra),
                sqlglot_check=cfg.ENABLE_SQLGLOT_CHECK,
            )
            try:
                res = anonymize(src.text, existing_mapping=existing, options=opts)
            except (SqlLexError, PlaceholderCollisionError, AdjacentTokenError) as exc:
                raise UserError(str(exc)) from None
        except UserError as exc:
            return _render_anonymize(error=str(exc), sql=form.get("sql", ""))
        if res.mapping.source_encoding is None:
            res.mapping.source_encoding = src.codec
        job = Job(kind="anonymize", sql=res.anonymized_sql, mapping=res.mapping,
                  label=_label(res.stripped_sql), leak_ok=res.leak_report.ok)
        _remember(job)
        return _render_anonymize(result=res, job=job, encoding=src.encoding,
                                 sql=src.text,
                                 prompt_text=with_instructions(res.anonymized_sql), opts=opts)

    @app.get("/deanonymize")
    def deanonymize_page() -> str:
        return _render_deanonymize()

    @app.post("/deanonymize")
    def deanonymize_post() -> str:
        form = request.form
        try:
            src = _read_sql("sql", "sql_file")
            if not src.text.strip():
                raise UserError("Paste the SQL returned by the AI or upload it as a file.")
            mapping = _read_mapping("mapping_job", "mapping_file", required=True)
            assert mapping is not None
            try:
                res = deanonymize(src.text, mapping)
            except SqlLexError as exc:
                raise UserError(str(exc)) from None
        except UserError as exc:
            return _render_deanonymize(error=str(exc), sql=form.get("sql", ""),
                                       selected=form.get("mapping_job", ""))
        job = Job(kind="restore", sql=res.restored_sql, mapping=mapping, label=_label(res.restored_sql))
        _remember(job)
        return _render_deanonymize(result=res, job=job, encoding=src.encoding,
                                   sql=src.text,
                                   selected=form.get("mapping_job", ""))

    # -------------------------------------------------------- downloads
    @app.get("/jobs/<job_id>/anonymized.sql")
    def download_anonymized(job_id: str) -> Response:
        job = _job_or_404(job_id, "anonymize")
        if not job.leak_ok:
            abort(403, description="The leak check failed for this job: download is blocked.")
        return _attachment(job.sql.encode("utf-8"), f"anonymized_{job_id[:8]}.sql", "application/sql")

    @app.get("/jobs/<job_id>/mapping.json")
    def download_mapping(job_id: str) -> Response:
        job = _job_or_404(job_id, "anonymize")
        assert job.mapping is not None
        return _attachment(job.mapping.to_json().encode("utf-8"), job.mapping.filename(),
                           "application/json")

    @app.get("/jobs/<job_id>/restored.sql")
    def download_restored(job_id: str) -> Response:
        job = _job_or_404(job_id, "restore")
        codec = (job.mapping.source_encoding if job.mapping else None) or "utf-8"
        try:
            body = job.sql.encode(codec)
        except (UnicodeEncodeError, LookupError):
            codec, body = "utf-8", job.sql.encode("utf-8")
        if codec == "utf-16-le":
            body = b"\xff\xfe" + body
        elif codec == "utf-16-be":
            body = b"\xfe\xff" + body
        return _attachment(body, f"restored_{job_id[:8]}.sql", "application/sql")

    return app


def _render_anonymize(**ctx) -> str:  # type: ignore[no-untyped-def]
    cfg = _cfg()
    ctx.setdefault("opts", AnonymizeOptions(anonymize_numbers=cfg.ANONYMIZE_NUMBERS,
                                            anonymize_aliases=cfg.ANONYMIZE_ALIASES))
    return render_template(
        "anonymize.html",
        page="anonymize",
        jobs=_store().list(_session_jobs(), kind="anonymize"),
        allowlist=", ".join(cfg.ALLOWLIST),
        ai_instructions=AI_INSTRUCTIONS,
        **ctx,
    )


def _render_deanonymize(**ctx) -> str:  # type: ignore[no-untyped-def]
    return render_template(
        "deanonymize.html",
        page="deanonymize",
        jobs=_store().list(_session_jobs(), kind="anonymize"),
        **ctx,
    )


def _configure_logging() -> None:
    if not logging.getLogger().handlers:
        logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    # werkzeug's dev-server request log would duplicate ours (and include query strings)
    logging.getLogger("werkzeug").setLevel(logging.WARNING)


if __name__ == "__main__":  # pragma: no cover
    from waitress import serve

    _cfg_main = Config.from_env()
    serve(create_app(_cfg_main), host=_cfg_main.HOST, port=_cfg_main.PORT, threads=_cfg_main.THREADS)
