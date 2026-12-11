# CLAUDE.md — SQL Anonymizer (internal tool)

## 1. What we are building

An internal web tool (Python API + Next.js frontend, run with Docker) that lets engineers send T-SQL scripts to an external AI for optimization **without exposing any real object names or data values**.

The tool has two steps:

1. **Anonymize.** The user pastes or uploads a T-SQL script. The tool removes all comments, then replaces every sensitive identifier and string literal with a neutral placeholder. It also produces a **mapping** (placeholder ↔ original).
2. **De-anonymize.** The user pastes or uploads the optimized script that the AI returned, along with the mapping. The tool puts the original names and values back.

The tool **never calls any AI or external service**. The user copies the anonymized SQL to the AI themselves. The tool's only job is to transform text reliably and securely.

### Guiding principles (in priority order)

1. **Fail closed.** If the tool is unsure whether a token is sensitive, it anonymizes the token. A leaked name is a security incident. An over-anonymized keyword is only an inconvenience.
2. **Lossless round-trip.** `deanonymize(anonymize(sql)) == strip_comments(sql)` must hold byte for byte, whitespace included.
3. **Core logic is independent of the UI.** All anonymization logic lives in a pure-Python package (`backend/sqlanon/`) with no web-framework imports. The FastAPI app is a thin layer on top, and the Next.js frontend only displays: it never anonymizes, restores, validates mappings or decides whether a leak blocks output.
4. **Nothing sensitive leaves the server or ends up in logs.** Never log SQL content, mappings or literals (API logs, Next.js logs, browser console). Sensitive data stored at rest is encrypted with a key that is not in the database (§7).

---

## 2. Tech stack and constraints

- **Backend:** Python 3.12 (3.11+ supported), **FastAPI** served by **uvicorn with one worker** (an in-memory cache needs a single process; endpoints that call `sqlanon` or the database are plain `def`, not `async def`). Pydantic models define every request and response.
- **Database:** **PostgreSQL 16** through SQLAlchemy 2 (synchronous) with **Alembic** migrations. Unit tests run on SQLite in memory; tests marked `pg` need PostgreSQL.
- **Frontend:** **Next.js** (App Router) + **React** + **TypeScript**, Node 24 LTS. **Tailwind CSS v4** (build time) with the design tokens in `app/globals.css` (same visual language as the team's other internal tools: IBM Plex Sans/Mono self-hosted via `@fontsource`, warm neutral surfaces, one blue accent). **lucide-react** icons. **CodeMirror 6** for every SQL box (T-SQL highlighting, placeholders coloured by category, hover shows the real name, near-miss underlines). Shared UI primitives live in `components/ui/`; no UI kit, no state or data-fetching library. TypeScript API types are generated from the API's OpenAPI schema.
- **Containers:** Docker Compose with four services: `gateway` (nginx, the only published one), `web` (Next.js), `api`, `db`. The gateway routes `/api/*` to `api` and everything else to `web` (same origin, no CORS), and sets `X-Forwarded-For` to the real client address for the audit log. All four sit on an internal network without internet access.
- **Tests:** pytest (backend), Vitest + React Testing Library (frontend components), Playwright (end-to-end).
- Optional: **sqlglot** (`dialect="tsql"`), used only as a sanity check (see §6.6). The core must work without it.
- Pin all dependencies (`backend/requirements.txt`, `frontend/package-lock.json`). Keep dependencies minimal. This runs in a restricted corporate environment: no outbound network at run time; building the frontend image needs an npm registry or mirror.
- Only dialect in scope: **Microsoft SQL Server / T-SQL**.

The detailed design (API contract, schema, phases) is in `docs/PLAN_docker_auth_postgres.md`.

---

## 3. Project layout

```
sql-anonymizer/
├── claude.md, README.md, docs/
├── docker-compose.yml, .env.example
├── gateway/                      # nginx reverse proxy (Dockerfile, nginx.conf)
├── samples/                      # test scripts for manual checks
├── backend/
│   ├── Dockerfile, docker/entrypoint.sh, requirements.txt
│   ├── app/                      # FastAPI: main.py, routers/, schemas.py, deps.py, auth.py,
│   │                             # middleware.py, db.py, repositories.py, crypto.py,
│   │                             # restore_cache.py, config.py, cli.py
│   ├── alembic.ini, migrations/
│   ├── sqlanon/                  # core library: NO web-framework imports
│   │   ├── __init__.py           # public API: strip_comments, anonymize, deanonymize
│   │   ├── lexer.py, comments.py, keywords.py, classify.py
│   │   ├── anonymize.py, deanonymize.py, mapping.py, leakcheck.py
│   │   ├── encoding.py, sqlcmd.py, sanity.py, prompt.py, __main__.py (CLI)
│   └── tests/                    # fixtures/*.sql + test_*.py
└── frontend/
    ├── Dockerfile, package.json, next.config.ts, middleware.ts
    ├── app/                      # pages: anonymize, deanonymize, login, account, history, admin
    ├── components/, lib/api.ts, lib/api-types.ts (generated)
    └── tests/                    # Vitest; e2e/ for Playwright
```

---

## 4. Public API of `sqlanon`

```python
def strip_comments(sql: str) -> str: ...

def anonymize(sql: str, *, existing_mapping: Mapping | None = None,
              options: AnonymizeOptions | None = None) -> AnonymizeResult: ...
# AnonymizeResult: anonymized_sql, mapping, stats, kept_words, leak_report

def deanonymize(sql: str, mapping: Mapping) -> DeanonymizeResult: ...
# DeanonymizeResult: restored_sql, report (unknown identifiers, unused placeholders,
#                    near-miss placeholders, warnings)
```

`existing_mapping` lets several scripts share one mapping, so the same table gets the same placeholder everywhere. This is needed for batch work (milestone 3).

---

## 5. The lexer (the foundation, so build and test it first)

Write a **hand-written, lossless T-SQL tokenizer**. Do not use regex-replace across the whole script. Concatenating every token's text must reproduce the input exactly.

Token types: `WHITESPACE`, `NEWLINE`, `LINE_COMMENT`, `BLOCK_COMMENT`, `STRING`, `NUMBER`, `WORD` (unquoted identifier or keyword), `BRACKET_IDENT` (`[...]`), `QUOTED_IDENT` (`"..."`), `VARIABLE` (`@x`), `SYSTEM_VARIABLE` (`@@ROWCOUNT`), `TEMP_TABLE` (`#t`, `##t`), `OPERATOR`/`PUNCT` (`.`, `,`, `(`, `)`, `;`, `=`, `<>`, `::`, etc.), `BATCH_SEP` (`GO` alone on a line, optionally followed by a count), `SQLCMD` (lines starting with `:`, e.g. `:setvar`).

T-SQL rules to handle correctly:

- Strings: `'...'` with `''` escaping, `N'...'` Unicode prefix, multi-line strings.
- Bracket identifiers: `[...]` with `]]` escaping. They may contain spaces, dots, dashes or keywords, e.g. `[Order Details]`, `[Date]`, `[a.b]`.
- Double-quoted identifiers (`QUOTED_IDENTIFIER ON`).
- **Nested** block comments: T-SQL allows `/* a /* b */ c */`.
- `--` and `/*` inside strings or brackets are **not** comments.
- Numbers: integers, decimals, scientific notation, `0x` hex/binary literals, money literals such as `$12.50`.
- Unterminated string, bracket or comment: raise a clear `SqlLexError` with line and column. Do not guess.

### Input decoding

SSMS often saves files as **UTF-16 LE with BOM**. Detect the encoding from the BOM (UTF-8-SIG, UTF-16 LE/BE). Otherwise try UTF-8, then fall back to cp1252. Show the detected encoding in the UI. Normalize line endings for processing but preserve the original style on output.

---

## 6. Processing pipeline

### 6.1 Comment removal (always the first step)

- Remove every `LINE_COMMENT` and `BLOCK_COMMENT` token.
- Keep the newline that ended a line comment.
- If removing a block comment would join two tokens (`SELECT/*x*/col`), replace it with a single space.
- Afterwards, strip trailing whitespace on each line and collapse 3+ consecutive blank lines into one.
- Optimizer hints are **not** comments (`OPTION (...)`, `WITH (NOLOCK)`) and must be kept.

### 6.2 What gets anonymized

| Category | Examples | Placeholder |
|---|---|---|
| Database names | `SalesDB` in `SalesDB.dbo.Orders` | `db_0001` |
| Schema names | `Sales`, `stg` | `sch_0001` |
| Tables | `Orders`, `[Order Details]` | `tbl_0001` |
| Views | detected via `CREATE/ALTER VIEW` | `vw_0001` |
| Stored procedures | `CREATE PROC`, `EXEC x` | `proc_0001` |
| User functions | `dbo.fnX(...)`, `CREATE FUNCTION` | `fn_0001` |
| Table-like object, kind unknown | `FROM X` where X could be a table or a view | `obj_0001` |
| Columns (and column aliases) | `CustomerName`, `AS Total` | `col_0001` |
| Table aliases | `o`, `cust` | `a_0001` |
| CTE names | `WITH cte_sales AS (...)` | `cte_0001` |
| Local variables / parameters | `@CustomerId` | `@v_0001` |
| Temp tables / table variables | `#Staging`, `##Global`, `@tbl` | `#tmp_0001`, `##gtmp_0001`, `@v_…` |
| Other named objects | indexes, constraints, triggers, synonyms, linked servers, labels, cursors | `obj_0001` |
| **String literals** | `'EMEA'`, `N'Zürich'` | `'str_0001'` (keep the `N` prefix) |

**Not anonymized (kept as is):**

- T-SQL reserved keywords, plus ODBC and common contextual keywords (`OVER`, `PARTITION`, `ROWS`, `OUTPUT`, `READONLY`, `MATCHED`, `TRY_CONVERT`, …).
- Data types (`INT`, `NVARCHAR`, `DATETIME2`, `DECIMAL(18,2)`, …).
- Table hints and query hints (`NOLOCK`, `FORCESEEK`, `RECOMPILE`, `MAXDOP`, `OPTIMIZE FOR`, …).
- **Built-in function names, only when they are followed by `(`** (`SUM(`, `DATEADD(`, `ISNULL(`). A column named `Year` stays sensitive. `YEAR(` is a function.
- Date-part arguments (`DATEADD(day, …)`, `DATEPART(month, …)`).
- System objects: `sys.*`, `INFORMATION_SCHEMA.*`, `@@` system variables, `sp_executesql` and other documented system procedures.
- A configurable allowlist that defaults to `dbo`, `sys`, `INFORMATION_SCHEMA`, `master`, `tempdb`, `msdb`.
- Numeric literals. Anonymizing them is a config option, off by default.

**Bracketed or double-quoted identifiers are always treated as identifiers**, even when their content is a keyword (`[Date]`, `[User]`).

`keywords.py` must contain **comprehensive** lists taken from Microsoft's documentation (reserved keywords, data types, built-in functions, hints). Add a comment that names the source. A missing keyword only makes the tool over-anonymize, which is safe. A wrong entry in the "keep" lists can leak data, so be conservative about what goes in.

### 6.3 Classification (`classify.py`)

Classification only picks the placeholder **prefix**. Reversibility never depends on it. Use token context, not a full parser, so that procedural T-SQL (`DECLARE`, `IF/BEGIN/END`, `WHILE`, `TRY/CATCH`, cursors, `MERGE`, `GO` batches) works.

- Multi-part names `a.b.c.d` are read right to left: object, schema, database, server (linked server goes to `obj_`).
- Context after `FROM`, `JOIN`, `INTO`, `UPDATE`, `MERGE [INTO]`, `USING`, `TABLE`, `TRUNCATE TABLE`, `DELETE [FROM]` means a table-like object.
- Context after `EXEC`/`EXECUTE` means a procedure. `CREATE/ALTER VIEW|PROC|FUNCTION|TRIGGER|INDEX` gives the kind directly.
- A word right after a table reference (optionally after `AS`) is a table alias. `alias.word` means `word` is a column.
- `WITH name AS (` or `, name AS (` at the CTE level means a CTE.
- Anything else that is not a keyword is a column, or `obj_` if unclear.
- If a name is seen with several kinds, the first-seen kind sets the prefix and all kinds are recorded in the mapping.

### 6.4 Mapping rules

- Matching is **case-insensitive and quote-insensitive** (SQL Server default collation): `Orders`, `orders`, `[Orders]` and `"Orders"` all get the same placeholder.
- One placeholder per distinct normalized name, **across categories**. If a table and a column share a name, they share a placeholder. That keeps things simple and reversible.
- The same string literal value gets the same placeholder, so the AI can still see that two values are equal.
- Keep the original token's quoting style in the anonymized output: `[Order Details]` becomes `[tbl_0002]`, and `Orders` becomes `tbl_0001`.
- Number placeholders in order of first appearance, zero-padded to 4 digits (use more if needed).
- **Collision guard:** if the input already contains a token matching a placeholder pattern (`^(db|sch|tbl|vw|proc|fn|obj|col|a|cte|str|tmp|gtmp|v)_\d+$`), stop with a clear error.

### 6.5 Leak check (runs after every anonymization)

- Scan the anonymized output for every original value in the mapping, case-insensitively and on word boundaries. Also check names longer than 3 characters as substrings.
- If anything matches, **block** the output (no copy or download) and show the matching location.
- Also return a **"kept words" list**: every distinct word token kept as a keyword or built-in. The UI shows it so a human can spot a real name that was wrongly kept.

### 6.6 Optional sanity check

If sqlglot is installed, parse both the comment-stripped original and the anonymized SQL with `dialect="tsql"`. If the original parses and the anonymized version does not, show a warning (never block). If sqlglot can't parse the original (common with procedural T-SQL), skip the check silently.

### 6.7 De-anonymization

The AI will restructure the script, so expect new aliases, new CTEs, new temp tables, reformatting, changes in case, and changes in quoting.

- Tokenize the returned SQL with the same lexer.
- Replace placeholders case-insensitively, in identifiers (bare, bracketed, quoted) and as string literal content (`'str_0001'`, `N'str_0001'`).
- When restoring an identifier: if the original was bracketed, or **needs** brackets (contains a space or special character, or is a reserved word), add `[...]`, even if the AI dropped them. Otherwise keep the AI's quoting choice.
- Restore string literals with their original exact text, including the `N` prefix and escaping.
- Report:
  - **Unknown identifiers**: new non-keyword words the AI introduced, such as new aliases or CTE names. Keep them as is and list them for review.
  - **Unused placeholders**: in the mapping but missing from the AI output. This is informational, since the AI may have removed redundant code.
  - **Near-miss placeholders**: tokens that look like a placeholder but don't match exactly (`tbl_001`, `tbl0001`, `TBL_0001x`). These are **warnings**, shown prominently, because the AI probably changed a name.
  - **Comments added by the AI**: keep them and flag them. Placeholders inside them are restored too (as plain names); a mangled one is a near miss. If a restored value would break the comment (`*/` in a block comment, a line break in a `--` comment), the comment is left unchanged with a warning.

---

## 7. Mapping persistence: JSON download plus encrypted server-side storage

### JSON file (the portable, durable copy)

```json
{
  "format": "sqlanon-mapping",
  "version": 1,
  "job_id": "uuid4",
  "created_at": "ISO-8601 UTC",
  "dialect": "tsql",
  "source_sha256": "hash of the comment-stripped input",
  "options": { "anonymize_numbers": false, "allowlist": ["dbo", "..."] },
  "entries": [
    { "placeholder": "tbl_0001", "original": "Orders", "original_token": "[Orders]",
      "kinds": ["table"], "needs_brackets": false, "occurrences": 3 }
  ]
}
```

- File name: `mapping_<job_id_short>_<YYYYMMDD-HHMM>.json`.
- On upload, validate the format, version and schema strictly, and reject invalid files with a clear message.
- The file contains the real names, so the UI must label it **"Confidential: keep internal, never send to the AI"**.

### Server-side storage (PostgreSQL)

- **Naming:** what the UI calls a *job* is a row of `work_items` (title, reason, reference, target, notes; the first four free-text fields encrypted). Each anonymization or restore inside it is a *run*: a row of the historical `jobs` table, linked by `jobs.work_item_id`. Download URLs (`/api/jobs/{id}/...`) take run ids; `/api/work-items` manages jobs.
- Every job and run is owned by the user who created it; users only ever see their own.
- The mapping and the anonymized SQL are stored **encrypted** (Fernet/MultiFernet, key `DATA_ENCRYPTION_KEY`, not in the database), and only if `STORE_MAPPINGS=true`. The job label (first line of the script) is encrypted too.
- The **original SQL is never stored**. The **restored SQL is never stored in the database**: it is kept in the API's memory for one hour so the download button works.
- Encrypted blobs are deleted after `JOB_RETENTION_DAYS`; metadata rows and audit events stay.
- `audit_events` records who did what and when. Its `details` hold counts, flags and IDs only, never SQL, identifiers, literals or mapping entries.
- The session cookie (signed with `SECRET_KEY`) holds only the user ID and the CSRF token. Refuse to start in production mode if a required secret is missing.

---

## 8. Configuration (`backend/app/config.py`, overridable by environment variables)

`SECRET_KEY`, `SQLANON_ENV` (`production`/`development`), `DATABASE_URL`, `DATA_ENCRYPTION_KEY` (comma-separated for rotation), `STORE_MAPPINGS` (default true), `JOB_RETENTION_DAYS` (default 30), `MAX_CONTENT_LENGTH` (default 10 MB), `SESSION_TTL_HOURS`, `LOGIN_MAX_FAILURES` (default 5), `LOGIN_LOCK_MINUTES` (default 15), `SESSION_COOKIE_SECURE` (default true in production), `TRUST_PROXY`, `ALLOWLIST` (comma-separated), `ANONYMIZE_NUMBERS` (bool), `ANONYMIZE_ALIASES` (default true), `ENABLE_SQLGLOT_CHECK` (default true if installed), `SEMANTIC_NAMING_ENABLED` / `SEMANTIC_NAMING_URL` / `SEMANTIC_NAMING_TOKEN` / `SEMANTIC_NAMING_TIMEOUT_SECONDS` (upcoming feature, inactive). Frontend: `API_INTERNAL_URL`. Documented in `.env.example` and the README.

---

## 9. UI (Next.js)

Every page requires a login (local accounts, managed by admins on the Users page or with `python -m app.cli`). Top bar: **My List** (the landing page), **Anonymize**, **Restore**, and for admins **Users** and **Audit log**; account menu with Change password and Log out.

### `/` My List

- The user's jobs: title, reference, reason, target, status (Draft, Anonymized, Blocked, Restored, Needs review, Expired), runs, last activity, retention, and a next-step button. Search over the (decrypted) details and a reason filter.
- **New job** asks for the details first (title required) and the first step, then opens Anonymize or Restore for that job. `/jobs/{id}` shows a job: details (editable), runs with their downloads, delete.
- Anonymize and Restore always work inside a job (a job picker appears without `?job=`). Re-anonymizing in a job keeps its placeholders by default.

### `/anonymize` Anonymize

- Input: a large collapsible textarea **or** a file upload (`.sql`, `.txt`), previewed in the box on selection; the server-decoded text and the detected encoding are shown after submit. The input collapses (showing its line count) once a result is displayed.
- Options (collapsed by default): anonymize numbers, anonymize aliases, extra allowlist entries, "extend an existing mapping" (JSON upload, or pick one of the user's jobs).
- Result:
  - Leak check status (green or red). Red: the API returns no anonymized SQL, and the UI shows the findings instead of the SQL box and buttons.
  - Anonymized SQL in a read-only monospace box, with **Copy**, **Copy with AI instructions** and **Download .sql** buttons.
  - **Download mapping (.json)** button, with the label **"Confidential: keep internal, never send to the AI"**.
  - Stats, collapsible "Kept words (please review)" list, collapsible mapping table.

### `/deanonymize`

- Input: the AI's SQL (paste or upload). Mapping source: a dropdown of the user's jobs **or** a JSON upload.
- Result: the restored SQL with **Copy** and **Download .sql**, and the §6.7 report with near-miss warnings at the top.

### `/admin/users`, `/admin/audit` (admins only)

- Users: create accounts (temporary password shown once), reset passwords, disable/enable/unlock, change roles; admins cannot disable or demote themselves.
- Audit log: events with filters; metadata only, never decrypted content.

### "Copy with AI instructions" (`backend/sqlanon/prompt.py`)

The instruction block is defined once in `prompt.py`; the API returns the full text to copy.

### Security for the web layer

- Compose publishes only `gateway`, on `127.0.0.1` by default; TLS is terminated by an internal reverse proxy.
- The API enforces login, roles, CSRF (`X-CSRF-Token` header) and the leak block. The frontend redirect to `/login` is cosmetic, never a security boundary.
- React renders untrusted text as text: never `dangerouslySetInnerHTML` (CodeMirror tooltips build DOM with `textContent`). Strict CSP with a per-request nonce; no inline scripts outside it. No `style={...}` props on server-rendered markup (inline style attributes violate the CSP): use Tailwind classes. CodeMirror receives the nonce for the `<style>` elements it injects.
- SQL, mappings and results live in React component state only: never in `localStorage`, `sessionStorage`, IndexedDB, cookies, URLs or `console.*`. All API calls use `cache: "no-store"`.
- Enforce `MAX_CONTENT_LENGTH` in the API (header and streamed bytes).
- Never log request bodies or query strings. Validation errors never echo the submitted value. The interactive API docs are off outside development (they load CDN assets).
- No CDN, no analytics, no remote fonts or images, `NEXT_TELEMETRY_DISABLED=1`.

---

## 10. Tests (required; write them alongside the code)

### Core invariant (property-style test over all fixtures)

```python
stripped = strip_comments(sql)
res = anonymize(sql)
assert deanonymize(res.anonymized_sql, res.mapping).restored_sql == stripped
assert res.leak_report.ok
```

### Fixtures to create in `tests/fixtures/` (each one realistic)

- Simple `SELECT`/`JOIN`/`GROUP BY` with aliases.
- Three-part and four-part names, mixed bracket and plain quoting, `[Order Details]`, `[Date]` as a column.
- Comments everywhere: line, block, nested block, `--` inside strings, `/*` inside brackets, comment at end of file with no newline.
- String literals with `''` escapes, `N'…'`, multi-line strings, and the same literal repeated.
- Stored procedure: `CREATE OR ALTER PROCEDURE` with parameters, `DECLARE`, `SET`, `IF/ELSE`, `BEGIN TRY/CATCH`, `WHILE`, `RETURN`.
- Temp tables `#t`, `##t`, table variables `@t TABLE(...)`, `SELECT … INTO #t`.
- CTEs (including recursive), window functions (`OVER (PARTITION BY … ORDER BY … ROWS BETWEEN …)`).
- `MERGE … WHEN MATCHED … OUTPUT inserted.*, deleted.*`.
- `CROSS APPLY` / `OUTER APPLY`, `PIVOT` / `UNPIVOT`.
- Table hints `WITH (NOLOCK)`, query hints `OPTION (RECOMPILE, MAXDOP 1)`.
- Dynamic SQL: `EXEC sp_executesql N'SELECT … FROM X WHERE id = @id', N'@id INT', @id = 5`. The SQL inside the string is anonymized as one string literal, which is expected. Document this limitation.
- Multiple batches separated by `GO`, plus `USE [SalesDB]`.
- A file saved as UTF-16 LE with BOM.
- Columns named like built-in functions (`Year`, `Month`, `Name`, `Type`, `Status`, `Value`).
- Input that already contains `tbl_0001`: the collision error is raised.

### De-anonymization tests

Hand-write "AI outputs" for several fixtures:

- reformatted SQL
- uppercase placeholders
- dropped brackets on `[Order Details]`
- a new CTE and new aliases
- a deleted redundant join
- a mangled placeholder (`tbl_001`)

Assert both the restored SQL and the report contents.

### API and frontend tests

Backend, with FastAPI's `TestClient`:

- the anonymize and de-anonymize happy path, JSON mapping download and re-upload, job listing
- leak-blocked output, oversized upload rejected, CSRF rejected, validation errors that do not echo input
- login, lockout, roles, and that every route requires a login
- user A cannot see user B's jobs; encrypted columns hold no plain names; nothing sensitive in audit details or logs

Frontend: component tests (Vitest) and end-to-end flows (Playwright) as listed in the plan.

---

## 11. Milestones (build in this order and keep tests green at each step)

1. **Core:** lexer, then comment removal, then anonymize/deanonymize, then the leak check and the full test suite. CLI entry point for quick manual use: `python -m sqlanon anonymize in.sql --out anon.sql --mapping map.json` and `python -m sqlanon deanonymize ai.sql --mapping map.json --out restored.sql`.
2. **Flask UI** (done, tagged `prototype-v1`): both pages, in-memory session store, JSON download/upload, copy buttons, AI instructions.
2b. **Platform** (in progress, see `docs/PLAN_docker_auth_postgres.md`): FastAPI JSON API, Next.js frontend, Docker Compose, login, PostgreSQL job storage and audit log.
3. **Batch mode:** upload several `.sql` files (or a `.zip`), anonymize them all with **one shared mapping**, download a zip of anonymized files plus the mapping, and later de-anonymize a zip of AI outputs.

---

## 12. Out of scope for now (don't build)

- Any call to an AI API or any outbound network request. **Planned exception, not active:** "Preserve semantic relationships" (`backend/app/semantic.py`, `docs/semantic-naming-service.md`) will send identifier names (never SQL, strings or numbers) to an **internal, approved** naming service. It is gated by `IMPLEMENTED = False` in code plus `SEMANTIC_NAMING_ENABLED`/`SEMANTIC_NAMING_URL`; every suggested name is validated fail-closed. Do not activate it without mapping v2 and security sign-off.
- Support for dialects other than T-SQL.
- SSO/LDAP, self-registration, password reset by email (local accounts only).
- Admin access to other users' mappings or SQL.
- Multi-process scaling of the API.
- Sending anonymized schema metadata (data types, indexes, row counts) to the AI. This is a possible future feature that would improve optimization quality.

---

## 13. Coding conventions

- Type hints everywhere. Use `dataclasses` for results and mapping entries in `sqlanon/`, Pydantic models for API bodies. TypeScript in strict mode on the frontend.
- Format with `ruff` and `black`, and keep functions small and pure in `sqlanon/`.
- Error messages must be actionable and include line and column when they relate to the SQL. They must **never echo sensitive content** into logs. Showing it in the user's own browser response is fine.
- Ask before adding any new dependency.
