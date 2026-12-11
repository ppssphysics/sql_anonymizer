# SQL Anonymizer (internal tool)

Send T-SQL scripts to an external AI for optimization **without exposing real object
names or data values**.

It runs as a small web application. You log in on **My List**, your jobs. **New job** asks for
a title, the reason (code optimisation, data modelling, debugging, ...), a reference, the target
database/server and notes, then takes you through the steps; everything stays together in the
job:

1. **Anonymize**: paste or upload a script. Comments are removed, then every table, column,
   alias, variable, temp table and string literal is replaced by a placeholder
   (`tbl_0001`, `col_0003`, `@v_0002`, `'str_0001'`, …). You get the anonymized SQL and a
   **mapping** (placeholder ↔ original).
2. **De-anonymize**: paste the SQL returned by the AI along with the mapping. The original names
   and values are put back, and a report lists anything suspicious.

The tool never calls an AI or any external service. You copy the anonymized SQL to the AI
yourself.

> The mapping JSON contains the real names. **Confidential: keep it internal and never send
> it to the AI.**

## Deploy with Docker

Requirements: Docker with Compose v2, and `openssl` to generate secrets. Building the images
needs an npm registry and a PyPI index (the public ones, or internal mirrors: see `NPM_REGISTRY`
and `PIP_INDEX_URL` in `.env.example`). Running the stack needs no internet access.

### 1. Configure

```bash
cp .env.example .env
openssl rand -hex 32                      # -> SECRET_KEY
openssl rand -hex 24                      # -> POSTGRES_PASSWORD
openssl rand -base64 32 | tr '+/' '-_'    # -> DATA_ENCRYPTION_KEY  (back this one up!)
```

Paste the three values into `.env`. The API refuses to start if one is missing or malformed,
and says which.

### 2. Start

```bash
docker compose up --build -d
docker compose ps        # all four services should become "healthy"
```

At start-up the API waits for the database, applies migrations, and purges expired content.

### 3. Create the first administrator

```bash
docker compose exec api python -m app.cli create-user alice --admin
```

It prints a temporary password, which must be changed at first login. Open
http://127.0.0.1:3000 (or your `WEB_BIND`/`WEB_PORT`) and log in.

### Architecture

```
browser ──> gateway (nginx, the only published port)
              ├── /api/* ──> api (FastAPI) ──> db (PostgreSQL 16, volume db-data)
              └── /*     ──> web (Next.js)
```

- All four containers share an internal network **without internet access**. Only the gateway
  is also on a network that publishes its port, by default on `127.0.0.1` only.
- Containers run as non-root users with read-only filesystems and all capabilities dropped
  (the database keeps the capabilities PostgreSQL needs).
- The gateway sets `X-Forwarded-For` to the real client address (overwriting any value the
  client sent), and the API records it in the audit log.
- Keep **one** API process. The restored SQL behind the "Download .sql" button lives in its
  memory for one hour; with `STORE_MAPPINGS=false`, so do mappings.

### Serving other machines

Put your internal TLS reverse proxy in front of the gateway and publish the gateway where the
proxy can reach it (`WEB_BIND=0.0.0.0`, or the proxy host's interface). Session cookies are
`Secure`, so users must come in over HTTPS. To record users' addresses rather than the
proxy's, uncomment the `set_real_ip_from` lines in `gateway/nginx.conf`, put your proxy's
address there, and rebuild: `docker compose up --build -d gateway`.

### Accounts

There is no self-registration. Administrators manage accounts on the **Users** page (admin
only): create an account, reset a password, disable or re-enable, unlock, change the role.
New and reset accounts get a temporary password that is shown once and must be changed at
first login. Admins cannot disable or demote their own account. Every change is in the audit
log, with the administrator who made it.

The same operations exist on the command line (needed for the very first administrator, or if
no admin can log in):

| Command (prefix: `docker compose exec api python -m app.cli`) | Effect |
|---|---|
| `create-user NAME [--admin]` | New account with a temporary password (printed once) |
| `set-password NAME` | Reset to a new temporary password (unlocks the account too) |
| `disable-user NAME` / `enable-user NAME` | Block or re-enable (enable also clears a lockout) |

Add `--password-stdin` to `create-user`/`set-password` to provide the password yourself.
Accounts are never deleted, so the audit trail stays attributable. After `LOGIN_MAX_FAILURES`
wrong passwords an account is locked for `LOGIN_LOCK_MINUTES`.

### What is stored, and for how long

| Data | Where | Retention |
|---|---|---|
| Job details (title, reference, target, notes) | PostgreSQL, **encrypted** | `JOB_RETENTION_DAYS` after the job's last activity, or until the user deletes the job |
| Original SQL you submit, SQL the AI returns | Nowhere (processed in memory) | — |
| Restored SQL | API memory only | 1 hour |
| Mapping, anonymized SQL, first line of the script | PostgreSQL, **encrypted** with `DATA_ENCRYPTION_KEY` | `JOB_RETENTION_DAYS` (30) after the run |
| Job metadata (sizes, counts, options, hashes) | PostgreSQL | Kept |
| Audit events (who, what, when, IP, outcome, counts) | PostgreSQL, append-only (a trigger rejects updates and deletes) | Kept |

Admins see the audit log at **Admin** in the top bar. It holds metadata only: no SQL, names,
values or mappings. Nobody, admins included, can open another user's jobs. Set
`STORE_MAPPINGS=false` to keep mappings and SQL out of the database; they then live in the API's
memory and are lost on restart (users should download the JSON mapping). Job details are still
stored, encrypted. Users can delete a job at any time: its details and stored content are erased
immediately; the audit log keeps a record that it existed.

### The encryption key

- **Back up `DATA_ENCRYPTION_KEY` separately from the database.** Without it, stored mappings
  cannot be read: the app says so and asks for the downloaded JSON mapping, which keeps working.
- Never put the key in the same backup as the database dump, or the encryption protects nothing.
- **Rotation:** set `DATA_ENCRYPTION_KEY=NEW_KEY,OLD_KEY` and restart the API
  (`docker compose up -d api`). New data uses the first key; old data stays readable. Once all
  jobs created with the old key have expired (after `JOB_RETENTION_DAYS`), remove the old key.

### Backup and restore

```bash
# backup (full dump in custom format: do not use --data-only, jobs reference each other)
docker compose exec -T db pg_dump -U sqlanon -d sqlanon -Fc > sqlanon-$(date +%Y%m%d).dump

# restore into a fresh stack
docker compose up -d db
docker compose exec -T db pg_restore -U sqlanon -d sqlanon --clean --if-exists < sqlanon-YYYYMMDD.dump
docker compose up -d
```

### Upgrades

```bash
git pull
docker compose up --build -d
```

Database migrations run automatically when the API starts. Back up first.

### Troubleshooting

- **A service is not healthy:** `docker compose logs api` (or `web`, `gateway`, `db`).
  The logs never contain SQL or names.
- **Port already in use:** change `WEB_PORT` in `.env`.
- **Login works on 127.0.0.1 but not from another machine over plain HTTP:** the session cookie
  is `Secure`. Use HTTPS (recommended), or set `SESSION_COOKIE_SECURE=false` for a trial.
- **"This job can no longer be read":** `DATA_ENCRYPTION_KEY` changed. Restore the old key
  (you can list it second), or upload the JSON mapping.
- **Someone forgot their password or is locked out:** `set-password NAME`.

## Local development

Backend (Python 3.11+):

```bash
cd backend
python -m venv .venv && .venv/bin/pip install -r requirements-dev.txt
SQLANON_ENV=development .venv/bin/alembic upgrade head        # creates ./sqlanon-dev.sqlite3
SQLANON_ENV=development DATABASE_URL=sqlite+pysqlite:///./sqlanon-dev.sqlite3 \
  .venv/bin/python -m app.cli create-user dev --admin
SQLANON_ENV=development .venv/bin/uvicorn app.main:create_app --factory --port 8080 --reload
```

In development mode the API uses SQLite, accepts non-Secure cookies, serves the interactive
API docs at `/api/docs`, and generates throw-away keys if none are set.

Frontend (Node 24+), in another terminal:

```bash
cd frontend
npm ci
npm run dev        # http://localhost:3000, forwards /api to http://127.0.0.1:8080
```

`API_INTERNAL_URL` changes where Next.js forwards `/api` (fixed at build time for production
builds). After changing an API response model, regenerate the frontend's types with
`npm run gen:openapi && npm run gen:api`: a backend test and `npm run check:api` fail until you do.

## Configuration reference

| Variable | Default | Meaning |
|---|---|---|
| `SECRET_KEY` | (required) | Signs session cookies. At least 32 characters in production. |
| `POSTGRES_PASSWORD` | (required, Compose) | Database password; Compose builds `DATABASE_URL` from it. |
| `DATABASE_URL` | (required in production) | e.g. `postgresql+psycopg://user:pass@db:5432/sqlanon` |
| `DATA_ENCRYPTION_KEY` | (required) | Fernet key(s), comma-separated for rotation. Encrypts job details, mappings and SQL. |
| `STORE_MAPPINGS` | `true` | Store encrypted mappings and anonymized SQL (`false`: metadata only) |
| `JOB_RETENTION_DAYS` | `30` | After this, stored content is deleted (metadata kept) |
| `SQLANON_ENV` | `production` | `development` relaxes the checks above, for local work only |
| `WEB_BIND` / `WEB_PORT` | `127.0.0.1` / `3000` | Where Compose publishes the gateway |
| `SESSION_COOKIE_SECURE` | `true` in production | Secure (HTTPS-only) session cookie |
| `SESSION_TTL_HOURS` | `8` | Logged out after this much inactivity |
| `LOGIN_MAX_FAILURES` / `LOGIN_LOCK_MINUTES` | `5` / `15` | Lockout after repeated wrong passwords |
| `MAX_CONTENT_LENGTH` | `10485760` | Maximum upload size in bytes (10 MB) |
| `ALLOWLIST` | `dbo,sys,INFORMATION_SCHEMA,master,tempdb,msdb` | Names never anonymized |
| `ANONYMIZE_NUMBERS` / `ANONYMIZE_ALIASES` | `false` / `true` | Defaults of the two options |
| `ENABLE_SQLGLOT_CHECK` / `SQLGLOT_MAX_CHARS` | `true` / `200000` | Optional parse check (warns only); skipped above this size |
| `TRUST_PROXY` | `true` in Compose | Take the client address from the gateway's `X-Forwarded-For` |
| `NPM_REGISTRY` / `PIP_INDEX_URL` | (public) | Build-time package mirrors |

FastAPI depends on the `opentelemetry-api` package. Without an SDK and an exporter (neither is
installed) it does nothing and sends nothing.

## Command line

```bash
cd backend
python -m sqlanon anonymize in.sql --out anon.sql --mapping map.json
python -m sqlanon deanonymize ai.sql --mapping map.json --out restored.sql
```

Other options: `--extend old_map.json` shares placeholders with an earlier script,
`--numbers`, `--keep-aliases`, `--allow Name1,Name2`, and `--encoding` (de-anonymize output).

## How it works

- `backend/sqlanon/` is the core library. It is pure Python with no web-framework imports; the
  FastAPI app (`backend/app/`) is a thin layer over it and the Next.js app (`frontend/`) only
  displays results. The API is `strip_comments`, `anonymize` and `deanonymize`.
- A hand-written, **lossless T-SQL lexer** handles `''` escapes, `N'…'`, `[…]]…]`,
  `"…"`, nested `/* /* */ */`, `GO [n]`, SQLCMD lines, money/hex/scientific numbers,
  `@var`, `@@sysvar`, `#temp` and `##temp`. Unterminated constructs raise an error with
  the line and column.
- Words are kept only when they are T-SQL keywords, data types, hints, built-in functions
  **followed by `(`**, date parts, allowlisted names or system objects (`sys.*`,
  `INFORMATION_SCHEMA.*`, documented `sp_*`). Words that are plausible column names
  (`Year`, `Name`, `Status`, `Value`, `Type`, `Date`, `Source`, …) are kept only in a precise
  syntactic position. Bracketed or quoted names are always anonymized.
  Sources and rules: `sqlanon/keywords.py`.
- Matching is case- and quote-insensitive, so `Orders`, `orders` and `[Orders]` share one
  placeholder. The **letter case of the placeholder prefix** encodes which spelling was used
  (`tbl_0001`, `TBL_0001`, `tBl_0001`, …), which makes the round trip byte-exact.
- **Leak check**: after every anonymization, the output is re-tokenized and scanned for every
  original value (exact on tokens, and as a substring for values longer than 3 characters). If
  anything matches, copy and download are blocked.
- The guarantee, checked by the tests over every fixture:
  `deanonymize(anonymize(sql)) == strip_comments(sql)`, byte for byte.

## Known limitations

- **Dynamic SQL** inside string literals (`EXEC sp_executesql N'SELECT … FROM X'`) is
  anonymized as **one string placeholder**, so the AI cannot see or optimize the query inside.
- Placeholder *kinds* (`tbl_` / `obj_` / `col_` …) come from token context, not a full parser.
  A wrong kind only changes the prefix and never affects reversibility. A table referenced only in
  `FROM`/`JOIN` gets `obj_`, because it may also be a view.
- A token glued to a hex literal (`0x1FName`) is refused with an error asking for a space,
  because the placeholder would merge with the literal.
- With "keep aliases" enabled, an alias that contains a real name (e.g. `CustomersCopy`) is
  correctly reported by the leak check and blocks the output.
- More than 2^n spellings of one name (n = letters in the prefix, e.g. 2 for `a_`) cannot all be
  encoded. Extra spellings are restored with the first-seen spelling, and a warning is shown.
- Comments that the AI adds are kept as is and flagged. Placeholders inside them are not restored.

## Tests

```bash
cd backend && .venv/bin/python -m pytest              # API + core (SQLite)
TEST_DATABASE_URL=postgresql+psycopg://USER:PASS@HOST:PORT/DB TEST_ALL_ON_PG=1 \
  .venv/bin/python -m pytest                          # the whole suite on PostgreSQL
cd frontend && npm test && npm run typecheck && npm run check:api
```

End-to-end tests (Playwright) run against a running stack. They create their own accounts
(`e2e-user`, `e2e-admin`, `e2e-newbie`) through the CLI, with random passwords:

```bash
cd frontend && npx playwright install --only-shell chromium     # once
E2E_BASE_URL=http://127.0.0.1:3000 \
E2E_CLI="docker compose -f ../docker-compose.yml exec -T api python -m app.cli" \
E2E_RESTART_CMD="docker compose -f ../docker-compose.yml restart api web" \
npm run test:e2e
```

`backend/tests/fixtures/*.sql` contains realistic scripts: joins, multi-part names, comments, strings,
procedures, temp tables, CTEs and windows, MERGE, APPLY/PIVOT, hints, dynamic SQL, GO
batches and SQLCMD, columns named like built-ins, a cursor and system views, and a UTF-16 LE
file with BOM.
`backend/tests/fixtures/collision.sql.txt` already contains a placeholder and must be refused.

## Upcoming: preserve semantic relationships

Anonymize → Options shows **Preserve semantic relationships** as *Coming soon*. Once it is
active, placeholders will get neutral but meaningful names (`tbl_party`, `col_party_key`), which
an **internal** AI service proposes from the real identifier names. The settings
(`SEMANTIC_NAMING_*`) exist already, but the feature stays off whatever they say until it is
finished. Design, service contract and remaining work: `docs/semantic-naming-service.md`.
`docker compose exec api python -m app.cli semantic-check` shows the status and tests a configured
service.

## Roadmap

- Milestone 3 (batch mode, not built yet): several files or a `.zip` anonymized with one
  shared mapping. The core already supports this through `existing_mapping`.
