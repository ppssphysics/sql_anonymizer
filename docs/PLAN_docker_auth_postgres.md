# Execution plan: Next.js frontend, Python API, Docker, login, PostgreSQL tracking

Handover document for the implementing agent. Read `claude.md` and `README.md` first; this
plan changes some of their rules (see Phase 0).

## 1. Where we are

A working prototype, 203 tests passing (`.venv/bin/python -m pytest`):

| Piece | Files | State |
|---|---|---|
| Core library | `sqlanon/` (lexer, classify, anonymize, deanonymize, leakcheck, mapping, …) | Done. Pure Python, no Flask. **Do not change it in this work.** |
| Web app | `app.py` (`create_app`), `templates/`, `static/` | Flask with server-rendered Jinja pages (`/`, `/deanonymize`), three download routes under `/jobs/<id>/…`, CSRF token in the session, security headers, access log without bodies. |
| Job storage | `session_store.py` (`Job`, `JobStore`) | In-memory dict with TTL. The signed cookie holds the list of job IDs. Lost on restart. |
| Config | `config.py` (`Config.from_env`) | Env vars; refuses to start in production without `SECRET_KEY`. |
| Server | waitress, single process | Run by hand; no container. |

There is no authentication, no database, no Dockerfile, no JavaScript build, and the folder is
not a git repository.

## 2. Where we are going

1. **Frontend:** a React application built with Next.js (TypeScript). It replaces the Jinja
   templates entirely.
2. **Backend:** the Flask layer is replaced by a **FastAPI** JSON API. It keeps all the logic; the frontend only displays.
3. **Containers:** `web` (Next.js), `api` (Python) and `db` (PostgreSQL) via Docker Compose.
4. **Login:** every page and API call requires a login. Accounts live in PostgreSQL.
5. **Tracking:** PostgreSQL records who did what and when (audit log) and every anonymization
   job (metadata, plus the mapping so a job can be restored after a restart or from another
   browser).

The core guarantees do not change: fail closed, lossless round trip, nothing sensitive in logs,
no outbound network calls at run time, no CDN assets.

## 3. Decisions baked into this plan

The owner should confirm these before work starts. Each one is isolated enough to change.

| # | Decision | Chosen default | Why / alternative |
|---|---|---|---|
| D1 | Login method | Local accounts (username + password hash in PostgreSQL). No self-registration: an admin creates users with a CLI command. Two roles: `user`, `admin`. | Simplest thing that works in a container. For SSO/LDAP later, keep the `users` table and swap the password check; Phase 5 isolates it in one module. |
| D2 | Is the mapping stored in the database? | **Yes, encrypted** with a key that is not in the database (`DATA_ENCRYPTION_KEY`, Fernet). Switchable with `STORE_MAPPINGS=false` (metadata only). | The mapping holds the real names. Storing it is what makes "restore after restart" possible; the external key means a database dump alone reveals nothing. |
| D3 | Is SQL text stored? | Original SQL: **never**. Anonymized SQL: yes, encrypted. Restored SQL: **never** in the database; kept in the API's memory with a 1-hour TTL for the download button only. | Original and restored SQL contain real names and are not needed later. |
| D4 | Retention | Jobs expire after `JOB_RETENTION_DAYS` (default 30): encrypted blobs are deleted, the metadata row and audit events stay. | Limits how long real names sit at rest. |
| D5 | Python dependencies | Add `fastapi`, `uvicorn`, `python-multipart` (uploads), `httpx` (test client), `SQLAlchemy`, `psycopg[binary]`, `alembic`, `cryptography`, `argon2-cffi` (password hashing). Keep `itsdangerous` (signed session cookie). Remove `Flask`, `waitress`, `Werkzeug`, `Jinja2`, `MarkupSafe`, `click`, `blinker`. | `claude.md` §13 says to ask before adding dependencies: this row is the request. The CLI uses `argparse` and settings stay a plain dataclass, so neither adds a package. |
| D6 | API process model | **One uvicorn worker** (`--workers 1`). Endpoints are plain `def` functions, so FastAPI runs them in its thread pool. | The in-memory store for restored SQL (D3) needs a single process. The core library is synchronous CPU work, so `async def` endpoints would block the event loop. |
| D7 | TLS | Not handled by the app. Compose publishes the `web` container on `127.0.0.1:3000`; an internal reverse proxy terminates TLS. `SESSION_COOKIE_SECURE` defaults to true in production. | Passwords must not travel over plain HTTP on a network. |
| D8 | Backend framework | **FastAPI**, replacing Flask. Pydantic models define every request and response; synchronous SQLAlchemy sessions. | The owner's choice. The Flask layer is ~330 lines, so the rewrite is contained; its test cases are ported one for one (Phase 1). The typed schemas also let the frontend types be generated instead of hand-written (4.2). |
| D9 | How the browser reaches the API | **Same origin.** The browser only talks to the `web` container; Next.js forwards `/api/*` to the `api` container (`rewrites` in `next.config`). The `api` container is not published. | No CORS, and the HttpOnly session cookie works unchanged. Fallback if the forwarder mishandles 10 MB uploads or download headers (checked in Phase 2): add an nginx container that routes `/api` to `api` and everything else to `web`. |
| D10 | Frontend stack | Next.js (App Router) + React + TypeScript, Node 22 LTS. Styling with CSS Modules (port the current `style.css`); no UI kit, no state library, no data-fetching library. Tests: Vitest + React Testing Library for components, Playwright for a few end-to-end flows. | Keeps the dependency list short for a restricted corporate environment. These npm packages are also part of the dependency request. |
| D11 | Where pages render | Pages are client components that call the API from the browser. The Next.js server holds no secrets and never sees SQL except as a pass-through forwarder. | Keeps all sensitive handling in one place (the API). |

**Build-time constraint to check with IT:** building the `web` image needs an npm registry
(public or an internal mirror). Run time needs no internet. Set `NEXT_TELEMETRY_DISABLED=1`,
do not use `next/font/google` or remote images.

### Implementation notes (decisions taken while building)

- **D9: the nginx fallback was taken** (`gateway/`). Next.js's `/api` rewrite does forward large
  uploads correctly once `proxyClientMaxBodySize` is raised, but it never sends
  `X-Forwarded-For`, so the API could not learn client addresses for the audit log. The gateway
  also streams uploads and lets the web container run without any route to the API.
- **D10: Node 24 LTS** instead of 22 (22 reaches end of life in April 2027).
- FastAPI's built-in body limit answers 413 outside the app's middleware (plain text, no
  security headers), so the upload limit is enforced in `app/middleware.py` instead; oversized
  bodies are drained before answering so proxies and browsers receive the error.
- Login answers 401 with one message for every failure, including lockouts (no 429), so the
  status code does not reveal which accounts exist or are locked.
- Logout is reachable without a session (idempotent; it can only clear the caller's session).

## 4. Target design

### 4.1 Layout after the work

```
sql-anonymizer/
├── docker-compose.yml
├── .env.example                  # documented variables, no real secrets
├── claude.md, README.md, docs/
├── backend/
│   ├── Dockerfile
│   ├── docker/entrypoint.sh      # wait for db, alembic upgrade head, start uvicorn
│   ├── requirements.txt
│   ├── app/
│   │   ├── main.py               # create_app(): middleware, routers, error handlers, lifespan
│   │   ├── routers/              # session.py, anonymize.py, jobs.py, admin.py, health.py
│   │   ├── schemas.py            # Pydantic request/response models (the API contract)
│   │   ├── deps.py               # get_db, current_user, require_admin, csrf_check
│   │   ├── auth.py               # password hashing, login, lockout
│   │   ├── middleware.py         # body-size limit, access log, security headers
│   │   ├── db.py                 # engine, session factory, models
│   │   ├── repositories.py       # JobRepository, AuditLog, UserRepository
│   │   ├── crypto.py             # Fernet / MultiFernet
│   │   ├── restore_cache.py      # in-memory TTL store for restored SQL (from session_store.py)
│   │   ├── config.py
│   │   └── cli.py                # python -m app.cli create-user | set-password | …
│   ├── alembic.ini, migrations/
│   ├── sqlanon/                  # unchanged
│   └── tests/
└── frontend/
    ├── Dockerfile                # multi-stage, Next.js standalone output
    ├── package.json, package-lock.json, tsconfig.json, next.config.ts
    ├── middleware.ts             # CSP nonce + redirect to /login when no session cookie
    ├── app/
    │   ├── layout.tsx            # top bar, session provider
    │   ├── page.tsx              # 1. Anonymize
    │   ├── deanonymize/page.tsx  # 2. De-anonymize
    │   ├── login/page.tsx
    │   ├── account/password/page.tsx
    │   ├── history/page.tsx
    │   └── admin/audit/page.tsx
    ├── components/               # SqlInput, CopyButton, LeakBanner, MappingTable, Report, …
    ├── lib/api.ts                # typed fetch wrapper, error handling
    ├── lib/api-types.ts          # generated from the API's OpenAPI schema; do not edit
    └── tests/                    # Vitest unit tests, e2e/ Playwright
```

This layout is the specification: routers, schemas, dependencies and repositories stay in
separate modules as shown.

### 4.2 API contract

All routes are under `/api`. JSON in and out, except the two POST routes that accept
`multipart/form-data` (file uploads) and the download routes. Every response has
`Cache-Control: no-store`.

| Method and path | Purpose | Response |
|---|---|---|
| `GET /api/healthz` | Liveness, checks `SELECT 1`. No login. | `{"status":"ok"}` |
| `GET /api/session` | Who am I. No login needed. | `{authenticated, user: {username, role, must_change_password} \| null, csrf_token}` |
| `POST /api/login` | `{username, password}` | same shape as `/api/session` |
| `POST /api/logout` | | `204` |
| `POST /api/account/password` | `{current_password, new_password}` | `204` |
| `GET /api/config` | UI defaults | `{allowlist, anonymize_numbers, anonymize_aliases, max_upload_bytes, ai_instructions, store_mappings, retention_days}` |
| `POST /api/anonymize` | multipart: `sql` or `sql_file`; `anonymize_numbers`, `anonymize_aliases`, `extra_allowlist`; `extend_job` or `extend_file` | `{job_id, encoding, source_text, leak_report: {ok, findings[]}, anonymized_sql \| null, prompt_text \| null, warnings[], stats, kept_words[], mapping_entries[], mapping_filename}` |
| `POST /api/deanonymize` | multipart: `sql` or `sql_file`; `mapping_job` or `mapping_file` | `{job_id, encoding, source_text, restored_sql, report: {near_misses[], warnings[], unknown_identifiers[], unused_placeholders[], ai_comments[], restored_count}}` |
| `GET /api/jobs?kind=&page=` | The caller's own jobs | `{items[], page, pages}` |
| `GET /api/jobs/<id>/anonymized.sql` | Download (403 if the leak check failed) | file |
| `GET /api/jobs/<id>/mapping.json` | Download | file |
| `GET /api/jobs/<id>/restored.sql` | Download, in the source encoding | file |
| `GET /api/admin/audit?user=&action=&from=&to=&page=` | Admin only | `{items[], page, pages}` |

Rules:
- `anonymized_sql` and `prompt_text` are `null` when the leak check fails. The server enforces the
  block; the UI only reflects it.
- `source_text` is the decoded upload, so the frontend can show it in the script box.
- Errors: `{"error": {"code", "message", "line"?, "col"?}}` with status 400 (bad input, lex
  error, collision, glued tokens, invalid mapping), 401 (not logged in), 403 (CSRF, role, leak
  block), 404, 413 (too large), 429 (locked out), 500 (`message` is always "Unexpected error").
- CSRF: every non-GET request must send the session's token in an `X-CSRF-Token` header. The
  frontend gets it from `/api/session`.
- Every route declares Pydantic request and response models in `schemas.py`. FastAPI generates
  the OpenAPI schema from them, and `frontend/lib/api-types.ts` is generated from that schema
  (`openapi-typescript`, a dev-only npm package; add it to the D10 request). A check fails the
  build when the generated file is out of date, so the two sides cannot drift.
- Validation errors: replace FastAPI's default 422 handler so errors use the shape above with
  status 400 and **do not echo the submitted value** (the default body includes the input, which
  could be SQL).
- The interactive docs (`/docs`, `/redoc`) load their assets from a CDN. Disable them
  (`docs_url=None, redoc_url=None`) outside development; serve `openapi.json` in development only.

### 4.3 Database schema (PostgreSQL 16)

Use portable SQLAlchemy types (`Uuid`, `JSON`, `LargeBinary`, `DateTime(timezone=True)`) so unit
tests can run on SQLite in memory. All timestamps are UTC.

**`users`**: `id` uuid pk · `username` text unique (lower-cased) · `password_hash` text ·
`role` (`user`/`admin`) · `is_active` bool · `must_change_password` bool · `failed_logins` int ·
`locked_until` timestamptz null · `created_at` · `last_login_at`.

**`jobs`**: `id` uuid pk (same as the mapping's `job_id`) · `user_id` fk (every read filters on
it) · `kind` (`anonymize`/`restore`) · `parent_job_id` uuid null (the mapping a restore used or an
anonymize extended) · `created_at` · `expires_at` · `source_sha256` · `source_encoding` ·
`original_chars`, `stripped_chars`, `output_chars` int · `placeholder_counts` json · `options`
json · `leak_ok` bool · `report_counts` json null (restore jobs: counts only) · `label_enc` bytea
null (first line of the script, encrypted because it contains real names) · `mapping_enc` bytea
null · `anonymized_sql_enc` bytea null.

**`audit_events`** (append-only): `id` bigint pk · `ts` timestamptz indexed · `user_id` uuid
null · `action` text · `outcome` (`ok`/`denied`/`error`) · `job_id` uuid null · `ip` text
(`REMOTE_ADDR`; trust `X-Forwarded-For` only when `TRUST_PROXY=true`, which is needed here because
requests arrive through the `web` container) · `details` json.

Actions: `login`, `login_failed`, `logout`, `password_changed`, `anonymize`, `anonymize_rejected`,
`leak_blocked`, `deanonymize`, `download_anonymized`, `download_mapping`, `download_restored`,
`mapping_uploaded`, `job_expired`, `user_created`, `user_disabled`.

**Hard rule for `details` and for every log line (API and Next.js):** never SQL text, never an
identifier, never a literal, never a mapping entry. Counts, booleans, IDs, encodings and error
class names only. For `login_failed`, store the attempted username only if it matches an
existing user.

### 4.4 Authentication

- Session: Starlette `SessionMiddleware` (cookie signed with `SECRET_KEY`), `same_site="strict"`,
  `https_only` in production, `max_age` from `SESSION_TTL_HOURS`. On login, clear the session
  first (prevents session fixation), then store `user_id` and a new CSRF token. The cookie holds
  only those two values.
- `deps.current_user` loads the user on every request and rejects inactive accounts;
  `deps.csrf_check` compares the `X-CSRF-Token` header on every non-GET route. Apply both at the
  router level so a new route cannot forget them.
- Passwords are hashed with Argon2id (`argon2-cffi`, library defaults).
- The API enforces login on everything except `/api/healthz`, `/api/session` and `/api/login`.
  This is the real protection.
- The Next.js `middleware.ts` redirects to `/login?next=<path>` when the session cookie is
  absent. This is for user experience only; it must not be treated as security. The frontend also
  redirects to `/login` on any 401 from the API. Validate `next` as a local path.
- Lockout: after `LOGIN_MAX_FAILURES` (default 5) consecutive failures, lock for
  `LOGIN_LOCK_MINUTES` (default 15). Same error message for unknown user, wrong password and
  locked account. Always run one hash verification, even for unknown users.
- Passwords: minimum 12 characters, no composition rules. Accounts created with a temporary
  password must change it before using the tool (API answers 403 with code
  `password_change_required` on other routes; the frontend sends the user to the change page).
- Deactivating a user takes effect on their next request.
- CLI inside the `api` container (`argparse`, no extra dependency):
  `python -m app.cli create-user <name> [--admin]`, `set-password <name>`, `disable-user <name>`,
  `purge-expired`.

### 4.5 Job persistence

- `JobRepository.add / get / list / purge_expired`. `get` returns nothing for another user's job,
  so routes answer 404.
- `session_store.JobStore` becomes `restore_cache.py`: an in-memory, lock-protected TTL store for
  restored SQL, keyed by `(user_id, job_id)`, TTL 1 hour. If the entry is gone, the download answers 404 with the message
  "run the restore again".
- `crypto.py`: `MultiFernet` from `DATA_ENCRYPTION_KEY` (comma-separated; first key encrypts, all
  decrypt, which allows rotation). Refuse to start in production if `STORE_MAPPINGS=true` and the
  key is missing or malformed. A blob that fails to decrypt gives the user "this job can no longer
  be read; upload the mapping JSON" (400), never a 500.
- Expiry: `purge-expired` nulls the three `*_enc` columns of expired jobs and writes `job_expired`
  events. Run it at container start and hourly from a background thread started in the app's `lifespan`
  handler.
- JSON mapping upload and download keep working as today; the file stays the portable copy.
- Database sessions: one synchronous SQLAlchemy session per request through the `get_db`
  dependency (commit on success, rollback on error, always closed).

### 4.5b Things Flask did for us that FastAPI does not

- **Upload size limit.** There is no `MAX_CONTENT_LENGTH`. `middleware.py` must reject a request
  whose `Content-Length` exceeds the limit and also count streamed bytes (the header can be
  absent or wrong), answering 413 in the error shape of 4.2.
- **Access log.** Start uvicorn with `--no-access-log` (its log includes query strings) and log
  method, path, status and timing from our own middleware, as today.
- **Unhandled errors.** Register a catch-all exception handler that logs only the exception
  class name and the path, and returns 500 with "Unexpected error". Never log the exception
  message or traceback locals: they can contain SQL.
- **Client IP behind the `web` container.** Use uvicorn's `--proxy-headers` with
  `--forwarded-allow-ips` set to the internal network when `TRUST_PROXY=true`.

### 4.6 Frontend behaviour

Feature parity with the current pages is the baseline. Use `templates/*.html` and `static/app.js`
as the reference for content and wording, then delete them.

- **Anonymize page:** collapsible script input (open when empty, collapsed with a line count once
  a result is shown), file picker that previews the file in the box on selection and shows the
  server-decoded `source_text` after submit, options (collapsed), extend-a-mapping (job dropdown
  or JSON upload). Result: leak banner (green/red with findings table), warnings, anonymized SQL
  in a read-only monospace box with **Copy**, **Copy with AI instructions**, **Download .sql**,
  the mapping download with the label "Confidential: keep internal, never send to the AI", stats,
  collapsible kept-words list, collapsible mapping table.
- **De-anonymize page:** script input, mapping source (job dropdown or JSON upload), restored SQL
  with **Copy** and **Download .sql**, report with near-miss warnings at the top.
- **Login, password change, history, admin audit** pages; top bar with username, History, Admin
  (admins only), Log out.
- **Sensitive data in the browser:** keep SQL, mappings and results in React component state
  only. Never write them to `localStorage`, `sessionStorage`, IndexedDB, cookies, the URL, or
  `console.*`. All API calls use `cache: "no-store"`. No analytics, no error-reporting service.
- **Rendering untrusted text:** always as React text nodes; never `dangerouslySetInnerHTML`.
- **Content Security Policy:** set in `middleware.ts` with a per-request nonce (Next.js needs
  inline bootstrap scripts): `default-src 'self'; script-src 'self' 'nonce-…' 'strict-dynamic';
  style-src 'self' 'nonce-…'; img-src 'self' data:; connect-src 'self'; frame-ancestors 'none';
  base-uri 'none'; form-action 'self'`. Verify against a production build, not `next dev`. Also
  send `X-Content-Type-Options: nosniff`, `Referrer-Policy: no-referrer`, `X-Frame-Options: DENY`.
- Downloads are plain links to the `/api/jobs/…` routes (same origin, cookie sent automatically).
- Accessibility baseline: labelled inputs, keyboard-usable collapsibles (native `<details>`),
  alerts announced with `role="alert"`.

### 4.7 Containers

**`backend/Dockerfile`**: `python:3.12-slim` pinned by digest, non-root user, no build tools in
the final image. Entrypoint: wait for the database, `alembic upgrade head`,
`python -m app.cli purge-expired`,
then `exec uvicorn app.main:create_app --factory --host 0.0.0.0 --port 8080 --workers 1 --no-access-log`
(plus the proxy flags of 4.5b).
Healthcheck on `/api/healthz`.

**`frontend/Dockerfile`**: multi-stage on `node:22-slim` pinned by digest. Stage 1 `npm ci` and
`next build` with `output: "standalone"`; stage 2 copies `.next/standalone`, `.next/static` and
`public`, runs `node server.js` as a non-root user. `NEXT_TELEMETRY_DISABLED=1` in both stages.
`API_INTERNAL_URL=http://api:8080` is read at run time by the rewrite rule.

**`docker-compose.yml`**
- `db`: `postgres:16` pinned, named volume, `pg_isready` healthcheck, no published port.
- `api`: depends on `db` (healthy), **no published port**, `read_only: true` with tmpfs `/tmp`,
  `cap_drop: [ALL]`, `no-new-privileges`.
- `web`: depends on `api` (healthy), published as `127.0.0.1:3000:3000`, same hardening flags.
- One internal network. No container needs outbound internet at run time.
- Secrets (`SECRET_KEY`, `DATA_ENCRYPTION_KEY`, `POSTGRES_PASSWORD`) from a git-ignored `.env`;
  commit `.env.example` with placeholders and the generation commands.

**Configuration variables added:** `DATABASE_URL`, `DATA_ENCRYPTION_KEY`, `STORE_MAPPINGS` (true),
`JOB_RETENTION_DAYS` (30), `LOGIN_MAX_FAILURES` (5), `LOGIN_LOCK_MINUTES` (15),
`SESSION_COOKIE_SECURE` (true in production), `TRUST_PROXY` (true in Compose),
`API_INTERNAL_URL` (frontend). Removed: `MAX_JOBS_PER_SESSION`, `THREADS`, `HOST`, `PORT`
(uvicorn flags replace them). Keep `config.py` as a plain dataclass read from the environment.

## 5. Phases

Work in this order. Each phase is a vertical slice: after it, both test suites pass and the app
works end to end. Commit at the end of each phase.

### Phase 0: Preparation
1. `git init`, commit the current state, tag it `prototype-v1` (the Jinja version stays runnable
   from that tag).
2. Move the Python code into `backend/` and create an empty `frontend/`. Fix paths so the 203
   tests pass from `backend/`.
3. Update `claude.md`:
   - §1 principle 4 and §7: mappings may be stored server-side, encrypted (D2, D3).
   - §2: replace "Flask, server-rendered Jinja, waitress, no build step, no JS framework" with
     FastAPI + uvicorn and the Next.js frontend; add Docker, PostgreSQL and the dependencies from D5 and D10.
   - §3 layout, §8 variables, §9 UI (now 4.6 of this plan), §10 tests.
   - §12: remove "authentication" and "persistent database storage" from out of scope.
4. Add the D5 Python dependencies, pinned. Flask stays installed until Phase 1 removes it.

Done when: repository exists with the tag, `claude.md` matches this plan, 203 tests pass.

### Phase 1: Rewrite the web layer in FastAPI
1. `schemas.py`: Pydantic models for every shape in 4.2, with converters from `AnonymizeResult`,
   `DeanonymizeResult`, `LeakReport`, mapping entries and reports.
2. `main.py`, `middleware.py`, `deps.py` and the routers for `/api/anonymize`,
   `/api/deanonymize`, the three downloads, `/api/session`, `/api/config`, `/api/healthz`.
   Implement everything in 4.5b now. Jobs still use the in-memory store and a job list in the
   session cookie for this phase (same behaviour as the prototype).
3. Port the helper logic from the Flask `app.py` unchanged in behaviour: input decoding
   (`_read_sql`, including CRLF normalization of pasted text and the `.sql`/`.txt` check),
   mapping source selection (`_read_mapping`), download encoding of restored files (UTF-16 BOM),
   attachment filenames, security headers, `Cache-Control: no-store`.
4. Delete the Flask `app.py`, `templates/`, `static/`, and the Flask-only dependencies.
5. Rewrite `tests/test_app.py` with FastAPI's `TestClient`, keeping every existing case: happy
   path, UTF-16 upload and restore in the source encoding, mapping download and re-upload,
   invalid mapping, extend a mapping, job listing, job cap, leak-blocked output
   (`anonymized_sql` is null and the download is 403), oversized upload (413, with and without a
   `Content-Length` header), CSRF rejected, user errors with line and column, no SQL in logs.
   Add: validation errors do not echo input; `/docs` is off in production mode; the app refuses
   to start in production without `SECRET_KEY`; a concurrent-requests test on the in-memory
   store (endpoints run in a thread pool).

Done when: backend tests pass, no Flask import remains, and the API can be driven with `curl`
for a full anonymize/restore cycle. (No UI at the end of this phase; use the `prototype-v1` tag
if one is needed.)

### Phase 2: Next.js frontend at parity
1. Scaffold `frontend/` (D10), generate `lib/api-types.ts` from the API schema and add the
   up-to-date check, write `lib/api.ts`, the `/api` rewrite, `middleware.ts` with the CSP.
2. Build the two pages and their components per 4.6 (no login yet).
3. Component tests: leak banner hides the SQL box and buttons when blocked; copy buttons copy
   the right text; file selection previews into the box; collapsible input state; report shows
   near misses first; API errors are displayed with line and column; untrusted SQL containing
   `<script>` is rendered as text.
4. Playwright: anonymize `samples/test_script.sql`, download the mapping, restore a hand-edited
   answer, check the report. Upload a 9 MB file and a UTF-16 file through the forwarder; check
   download filenames and encodings arrive intact. **If the forwarder fails these, switch to the
   nginx fallback of D9 now.**
5. Check the production build: no CSP violations in the console, no request to any external
   host, nothing written to browser storage.

Done when: the new UI does everything the Jinja UI did, running locally with `next start` and
the API side by side.

### Phase 3: Containerize
1. Both Dockerfiles, `docker-compose.yml` with `web` and `api`, `.env.example`, `.dockerignore`
   files.
2. README: "Run with Docker".

Done when: `docker compose up --build` serves the app on `127.0.0.1:3000`; only `web` is
published; containers run non-root with read-only filesystems; the Playwright suite passes
against the composed stack.

### Phase 4: Database foundation
1. `db.py` (engine, one session per request, the three models), Alembic and the first migration.
2. `crypto.py` with tests (round trip, wrong key fails cleanly, rotation).
3. Compose adds `db`; the entrypoint waits and migrates; `/api/healthz` checks the database.
4. Test fixtures: SQLite in memory by default; a `pg` marker for tests that need PostgreSQL.

Done when: the stack creates its schema from zero; `alembic downgrade base` then `upgrade head`
works on PostgreSQL.

### Phase 5: Authentication
1. Backend: `auth.py`, `cli.py`, the `current_user` / `require_admin` / `csrf_check`
   dependencies applied at router level (4.4).
2. Frontend: login page, password change page, session provider, top bar, redirect on 401,
   middleware redirect.
3. Backend tests: login success and failure, identical error messages, lockout and unlock,
   inactive user, forced password change, logout, new session after login, CSRF on login, every
   route answers 401 when logged out except the three open ones.
4. Frontend tests: redirect to login, `next` cannot leave the site, forced password change flow.
   Playwright: log in, work, log out, back button shows nothing sensitive.

Done when: nothing is reachable without a login, including direct calls to the API.

### Phase 6: Jobs in the database
1. `JobRepository`; switch the API to it (4.5); shrink `session_store.py`; purge thread and
   command.
2. Frontend: job dropdowns read `/api/jobs`; history page; update the "lost on restart" notices.
3. Tests: a job survives a new app instance; user A cannot read, list or download user B's jobs;
   the encrypted columns do not contain the plain names; `STORE_MAPPINGS=false` stores metadata
   only; expiry nulls the blobs and keeps the row; undecryptable blob gives the friendly error;
   restored SQL is never written to the database.

Done when: anonymize in one browser, restart the containers, log in from another browser, and
restore with the stored mapping.

### Phase 7: Audit log and admin page
1. `AuditLog.record(action, outcome, job_id=None, **details)` called from login, both POST
   routes, the downloads, mapping upload, the CLI and the purge; same transaction as the action
   where there is one.
2. `/api/admin/audit` and the admin page with filters and pagination.
3. Tests: one event per action with the right user, job and outcome; failed actions are
   recorded; a full cycle on a script with distinctive names leaves none of those names or
   literals in `audit_events`, in the non-encrypted `jobs` columns, or in the API and Next.js
   logs; non-admins get 403; the admin API returns no decrypted content.

Done when: an admin can answer "who anonymized what, when, and did they download the mapping"
from the audit page alone.

### Phase 8: Hardening and documentation
1. Startup checks for every required secret with actionable messages; cookie flags; `TRUST_PROXY`.
2. README: deployment, first admin, key generation, **key backup warning** (losing
   `DATA_ENCRYPTION_KEY` makes stored mappings unreadable), key rotation, database backup and
   restore, retention, upgrades, building behind an npm mirror.
3. Run the `pg` tests and the Playwright suite against the composed stack.
4. `npm audit` and a review of the final dependency lists on both sides.

Done when: a colleague can deploy from the README alone on a clean machine.

## 6. Rules for the implementing agent

- Do not modify `backend/sqlanon/` or its tests. If something there seems to need a change, stop
  and ask.
- All logic stays in Python. The frontend never anonymizes, restores, validates mappings or
  decides whether a leak blocks output.
- Keep routers thin: database access goes through `repositories.py`, and every request and
  response body is a Pydantic model from `schemas.py`.
- Endpoints that call `sqlanon` or the database are `def`, not `async def` (D6).
- No dependency beyond D5 and D10 without asking, on either side. Commit `package-lock.json`.
- Never log or store in clear: SQL text, identifiers, literals, mapping entries, passwords,
  hashes, keys, `DATABASE_URL`. This includes the browser console and Next.js server logs.
- Every schema change is an Alembic migration; never `create_all()` outside tests.
- No `dangerouslySetInnerHTML`, no browser storage for sensitive data, no external hosts.
- Write the tests of each phase with its code.

## 7. Risks to keep in mind

| Risk | Mitigation in this plan |
|---|---|
| The database becomes a store of every real schema name | External-key encryption (D2), retention (D4), `STORE_MAPPINGS=false`, no admin decrypt route |
| Lost encryption key | README backup warning; the downloaded JSON mapping remains a fallback |
| Sensitive text leaking into audit details or logs | Hard rule in 4.3, dedicated test in Phase 7 covering both containers |
| Frontend treated as a security boundary | API enforces login, roles, CSRF and the leak block; middleware redirect is cosmetic (4.4) |
| Next.js forwarder limits uploads or alters downloads | Explicit checks in Phase 2 with a named fallback (nginx, D9) |
| CSP weakened to make Next.js work | Nonce-based policy verified on a production build (4.6, Phase 2) |
| npm supply chain and build-time internet | Short dependency list (D10), lockfile, `npm ci`, pinned base images, `npm audit` in Phase 8, mirror question raised with IT |
| API and TypeScript types drifting apart | Types generated from the OpenAPI schema with an up-to-date check (4.2), end-to-end tests |
| Behaviour lost in the Flask-to-FastAPI rewrite (upload limit, log hygiene, error handling) | Explicit list in 4.5b; every existing app test ported in Phase 1 before anything else is built on top |
| Input echoed back by default validation errors, or CDN-loaded API docs | Custom validation handler and docs disabled outside development (4.2), both tested |
| SQLite tests hiding PostgreSQL differences | `pg`-marked tests and migration up/down on real PostgreSQL |
| Two uvicorn workers started by mistake | Restored-SQL download would intermittently 404; single-process constraint documented (D6) |

## 8. Explicitly out of scope

SSO/LDAP, self-registration, password reset by email, multi-process scaling, TLS termination in
the app, admin access to other users' mappings, a public or versioned API for other clients,
batch/zip mode (milestone 3 of `claude.md`, unchanged and still pending).
