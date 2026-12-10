# CLAUDE.md — SQL Anonymizer (internal tool)

## 1. What we are building

A small internal web tool, written in Python, that lets engineers send T-SQL scripts to an external AI for optimization **without exposing any real object names or data values**.

The tool has two steps:

1. **Anonymize.** The user pastes or uploads a T-SQL script. The tool removes all comments, then replaces every sensitive identifier and string literal with a neutral placeholder. It also produces a **mapping** (placeholder ↔ original).
2. **De-anonymize.** The user pastes or uploads the optimized script that the AI returned, along with the mapping. The tool puts the original names and values back.

The tool **never calls any AI or external service**. The user copies the anonymized SQL to the AI themselves. The tool's only job is to transform text reliably and securely.

### Guiding principles (in priority order)

1. **Fail closed.** If the tool is unsure whether a token is sensitive, it anonymizes the token. A leaked name is a security incident. An over-anonymized keyword is only an inconvenience.
2. **Lossless round-trip.** `deanonymize(anonymize(sql)) == strip_comments(sql)` must hold byte for byte, whitespace included.
3. **Core logic is independent of the UI.** All logic lives in a pure-Python package (`sqlanon/`) with no Flask imports. Flask is a thin layer on top. We plan to replace the front end later, so the core must be easy to reuse.
4. **Nothing sensitive leaves the server or ends up in logs.** Never log SQL content, mappings or literals.

---

## 2. Tech stack and constraints

- Python 3.11+
- **Flask** with server-rendered Jinja2 templates and plain HTML/CSS. Use a few lines of vanilla JS only for "copy to clipboard". No front-end build step and no JS framework.
- **waitress** as the production WSGI server (pure Python, works on Windows and Linux). Run it as a **single process**, multi-threaded, because the session store lives in memory.
- **pytest** for tests.
- Optional: **sqlglot** (`dialect="tsql"`), used only as a sanity check (see §6.6). The core must work without it.
- Pin all dependencies in `requirements.txt`. Keep dependencies minimal. This runs in a restricted corporate environment.
- Only dialect in scope: **Microsoft SQL Server / T-SQL**.

---

## 3. Project layout

```
sql-anonymizer/
├── CLAUDE.md
├── README.md                # how to install, run, deploy
├── requirements.txt
├── config.py                # settings (see §8)
├── app.py                   # Flask app factory + routes (thin)
├── session_store.py         # in-memory, TTL-based job store (server side)
├── sqlanon/                 # core library: NO Flask imports
│   ├── __init__.py          # public API: strip_comments, anonymize, deanonymize
│   ├── lexer.py             # T-SQL tokenizer (lossless)
│   ├── comments.py          # comment removal built on the lexer
│   ├── keywords.py          # T-SQL keywords, data types, built-ins, hints, system objects
│   ├── classify.py          # context-based classification of identifier tokens
│   ├── anonymize.py
│   ├── deanonymize.py
│   ├── mapping.py           # Mapping dataclasses + JSON (de)serialization + versioning
│   ├── leakcheck.py         # post-anonymization leak scan
│   └── prompt.py            # "copy with AI instructions" text
├── templates/
│   ├── base.html
│   ├── anonymize.html
│   └── deanonymize.html
├── static/
│   └── style.css
└── tests/
    ├── fixtures/            # *.sql inputs (see §10)
    ├── test_lexer.py
    ├── test_comments.py
    ├── test_anonymize.py
    ├── test_deanonymize.py
    ├── test_roundtrip.py
    ├── test_leakcheck.py
    └── test_app.py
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
  - **Comments added by the AI**: keep them, but flag them, since they may describe placeholders. Leaving them is harmless.

---

## 7. Mapping persistence: JSON download plus server-side session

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

### Session (for convenience in the same browser)

- `session_store.py`: an in-memory dict `job_id -> Job(mapping, anonymized_sql, created_at)` protected by a `threading.Lock`, with a TTL (default 8 h) and a per-session job cap (default 20). Purge expired jobs on every access.
- The Flask session cookie stores **only the list of job IDs**, never mappings or SQL. Flask cookies are signed but not encrypted.
- `SECRET_KEY` comes from an environment variable. Refuse to start in production mode if it is missing.
- A restart clears all sessions. The UI must say so and encourage downloading the JSON.

---

## 8. Configuration (`config.py`, overridable by environment variables)

`SECRET_KEY`, `HOST` (default `127.0.0.1`), `PORT` (default `8080`), `MAX_CONTENT_LENGTH` (default 10 MB), `SESSION_TTL_HOURS`, `MAX_JOBS_PER_SESSION`, `ALLOWLIST` (comma-separated), `ANONYMIZE_NUMBERS` (bool), `ANONYMIZE_ALIASES` (default true), `ENABLE_SQLGLOT_CHECK` (default true if installed).

---

## 9. UI (Flask + simple HTML)

Keep it plain, clean and fast. Two pages, with a top nav to switch between them.

### `/` Anonymize

- Input: a large textarea **or** a file upload (`.sql`, `.txt`). Show the detected encoding.
- Options (collapsed by default): anonymize numbers, anonymize aliases, extra allowlist entries, "extend an existing mapping" (JSON upload, or pick a session job).
- Result:
  - Leak check status (green or red). Red blocks the copy and download buttons.
  - Anonymized SQL in a read-only monospace box, with **Copy**, **Copy with AI instructions** and **Download .sql** buttons.
  - **Download mapping (.json)** button, with the confidentiality label.
  - Stats: number of placeholders per category, and the size before and after comment removal.
  - Collapsible "Kept words (please review)" list.
  - Collapsible mapping table (placeholder, original, kinds, occurrences).

### `/deanonymize`

- Input: the AI's SQL (paste or upload).
- Mapping source: a dropdown of this session's jobs (labelled with time and the first line of the SQL) **or** a JSON upload.
- Result: the restored SQL, with **Copy** and **Download .sql** buttons. The report from §6.7 sits next to it, with near-miss warnings at the top.

### "Copy with AI instructions" (`prompt.py`)

This puts a short instruction block in front of the anonymized SQL, for example:

> You are optimizing a Microsoft SQL Server (T-SQL) script. All identifiers and string values were replaced by placeholders (e.g. `tbl_0001`, `col_0003`, `'str_0002'`). Keep every placeholder **exactly** as written: do not rename, reformat, translate or invent placeholder names. You may add new aliases, CTEs or temp tables. Return only the full optimized script in one SQL code block, followed by a short list of the changes you made.

Keep the template in one editable place.

### Security for the web layer

- Bind to `127.0.0.1` by default. Deploying on an internal host is an explicit config change.
- Use Jinja autoescaping (SQL is untrusted text) and never `|safe` on user content.
- Add CSRF protection on POST forms. Use a simple per-session token so no extra dependency is needed.
- Set `MAX_CONTENT_LENGTH`.
- Never log request bodies. Configure Flask/waitress logging to show method, path, status and timing only.
- Don't load assets from a CDN. Everything is served locally.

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

### App tests

Use the Flask test client for:

- the anonymize and de-anonymize happy path
- JSON mapping download and re-upload
- session job listing
- leak-blocked output
- oversized upload rejected
- CSRF rejected

---

## 11. Milestones (build in this order and keep tests green at each step)

1. **Core:** lexer, then comment removal, then anonymize/deanonymize, then the leak check and the full test suite. CLI entry point for quick manual use: `python -m sqlanon anonymize in.sql --out anon.sql --mapping map.json` and `python -m sqlanon deanonymize ai.sql --mapping map.json --out restored.sql`.
2. **Flask UI:** both pages, the session store, JSON download/upload, copy buttons, AI instructions, and the README with run and deploy steps (`waitress-serve --host 127.0.0.1 --port 8080 --call app:create_app`).
3. **Batch mode:** upload several `.sql` files (or a `.zip`), anonymize them all with **one shared mapping**, download a zip of anonymized files plus the mapping, and later de-anonymize a zip of AI outputs.

---

## 12. Out of scope for now (don't build)

- Any call to an AI API or any outbound network request.
- Support for dialects other than T-SQL.
- Authentication or user management. The tool runs on a trusted internal host.
- Persistent database storage of mappings.
- Sending anonymized schema metadata (data types, indexes, row counts) to the AI. This is a possible future feature that would improve optimization quality.

---

## 13. Coding conventions

- Type hints everywhere. Use `dataclasses` for results and mapping entries.
- Format with `ruff` and `black`, and keep functions small and pure in `sqlanon/`.
- Error messages must be actionable and include line and column when they relate to the SQL. They must **never echo sensitive content** into logs. Showing it in the user's own browser response is fine.
- Ask before adding any new dependency.
