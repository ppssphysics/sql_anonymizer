# SQL Anonymizer (internal tool)

Send T-SQL scripts to an external AI for optimization **without exposing real object
names or data values**.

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

## Run with Docker (recommended)

Requirements: Docker with Compose v2. Building the web image needs access to an npm registry
(public, or an internal mirror via `NPM_CONFIG_REGISTRY`); running the stack needs no internet.

```bash
cp .env.example .env
# put a random value in SECRET_KEY:
python3 -c "import secrets; print(secrets.token_hex(32))"
docker compose up --build -d
```

Create the first administrator (prints a temporary password, to be changed at first login):

```bash
docker compose exec api python -m app.cli create-user alice --admin
```

Open http://127.0.0.1:3000 (change `WEB_BIND` / `WEB_PORT` in `.env` if the port is taken) and
log in. Other account commands: `create-user NAME`, `set-password NAME`, `disable-user NAME`,
`enable-user NAME` (see `python -m app.cli --help`). There is no self-registration.

- Only the `web` container (Next.js) is published, on the loopback interface by default. It
  forwards `/api/*` to the `api` container (FastAPI), which is not published and has no internet
  access.
- Containers run as non-root users with read-only filesystems and all capabilities dropped.
- To serve other machines, put your internal reverse proxy (with TLS) in front of `web`. Session
  cookies are `Secure` by default, so the app is meant to be reached over HTTPS (browsers also
  accept them on `http://127.0.0.1` and `http://localhost`).
- Keep **one** API process: jobs live in its memory and are lost when it restarts. Download the
  mapping JSON to keep a portable copy.

## Local development

Backend (Python 3.11+):

```bash
cd backend
python -m venv .venv && .venv/bin/pip install -r requirements-dev.txt
SQLANON_ENV=development .venv/bin/uvicorn app.main:create_app --factory --port 8080 --reload
.venv/bin/python -m pytest
```

Frontend (Node 24+), in another terminal:

```bash
cd frontend
npm ci
npm run dev                  # http://localhost:3000, forwards /api to http://127.0.0.1:8080
npm test                     # component tests (Vitest)
npm run typecheck
```

`API_INTERNAL_URL` changes where `/api` is forwarded (it is fixed at build time for production
builds). After changing an API response model, regenerate the frontend types:
`npm run gen:openapi && npm run gen:api` (both drift checks fail until you do).

End-to-end tests (Playwright) run against a running stack:

```bash
cd frontend && npx playwright install --only-shell chromium   # once
E2E_BASE_URL=http://127.0.0.1:3000 npm run test:e2e
```

### Configuration (environment variables)

| Variable | Default | Meaning |
|---|---|---|
| `SECRET_KEY` | (none) | Signs the session cookie. Required in production. |
| `SQLANON_ENV` | `production` | `development` allows a missing `SECRET_KEY`, enables `/api/docs`, non-Secure cookies. |
| `WEB_BIND` / `WEB_PORT` | `127.0.0.1` / `3000` | Where Compose publishes the web UI. |
| `SESSION_COOKIE_SECURE` | `true` in production | Secure session cookie (HTTPS only). |
| `SESSION_TTL_HOURS` | `8` | Lifetime of sessions and in-memory jobs |
| `MAX_CONTENT_LENGTH` | `10485760` | Maximum upload size in bytes (10 MB) |
| `MAX_JOBS_PER_SESSION` | `20` | Oldest jobs are dropped beyond this cap |
| `ALLOWLIST` | `dbo,sys,INFORMATION_SCHEMA,master,tempdb,msdb` | Names that are never anonymized (comma-separated) |
| `ANONYMIZE_NUMBERS` | `false` | Default for the "anonymize numeric literals" option |
| `ANONYMIZE_ALIASES` | `true` | Default for the "anonymize table aliases" option |
| `ENABLE_SQLGLOT_CHECK` | `true` if sqlglot is installed | Parse sanity check (warns, never blocks) |
| `SQLGLOT_MAX_CHARS` | `200000` | Skip the sanity check above this size (it is slow on big scripts) |
| `TRUST_PROXY` | `true` in Compose | Use the web container's `X-Forwarded-For` for client IPs |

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
cd backend && .venv/bin/python -m pytest
cd frontend && npm test
```

`backend/tests/fixtures/*.sql` contains realistic scripts: joins, multi-part names, comments, strings,
procedures, temp tables, CTEs and windows, MERGE, APPLY/PIVOT, hints, dynamic SQL, GO
batches and SQLCMD, columns named like built-ins, a cursor and system views, and a UTF-16 LE
file with BOM.
`backend/tests/fixtures/collision.sql.txt` already contains a placeholder and must be refused.

## Roadmap

- Milestone 3 (batch mode, not built yet): several files or a `.zip` anonymized with one
  shared mapping. The core already supports this through `existing_mapping`.
