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

## Install

Python 3.11+ is required.

```bash
python -m venv .venv
# Windows: .venv\Scripts\activate    Linux/macOS: source .venv/bin/activate
pip install -r requirements.txt
```

`sqlglot` is optional. It only adds a parse sanity check, and the tool works without it.

## Run

Local development (a random secret key is generated, so sessions reset on restart):

```bash
SQLANON_ENV=development python app.py          # http://127.0.0.1:8080
```

Production (waitress, single process, multi-threaded):

```bash
export SECRET_KEY="$(python -c 'import secrets; print(secrets.token_hex(32))')"
waitress-serve --host 127.0.0.1 --port 8080 --threads 8 --call app:create_app
```

On Windows PowerShell, set the key with `$env:SECRET_KEY = "<value>"`.

- The app **refuses to start in production mode without `SECRET_KEY`**.
- Run **one process only**. Session jobs live in memory, so several worker processes would not
  share them. Use threads instead.
- A restart clears every session job. Users should download the mapping JSON (the UI says so).
- The server binds to `127.0.0.1` by default. Serving it on an internal host is an explicit
  change: `HOST=0.0.0.0` (or `--host`), ideally behind your internal reverse proxy with TLS.
  Clipboard buttons use the modern clipboard API only on HTTPS or localhost. Elsewhere they
  fall back to the legacy copy command.
- To run it as a service, use NSSM or a scheduled task on Windows, or a systemd unit on Linux,
  running the `waitress-serve` command above with the environment variables set.

### Configuration (environment variables)

| Variable | Default | Meaning |
|---|---|---|
| `SECRET_KEY` | (none) | Signs the session cookie. Required in production. |
| `SQLANON_ENV` | `production` | `development` allows a missing `SECRET_KEY`. |
| `HOST` / `PORT` | `127.0.0.1` / `8080` | Used by `python app.py`. With waitress-serve, pass `--host`/`--port`. |
| `THREADS` | `8` | waitress threads (`python app.py`) |
| `MAX_CONTENT_LENGTH` | `10485760` | Maximum request size in bytes (10 MB) |
| `SESSION_TTL_HOURS` | `8` | Lifetime of in-memory jobs |
| `MAX_JOBS_PER_SESSION` | `20` | Oldest jobs are dropped beyond this cap |
| `ALLOWLIST` | `dbo,sys,INFORMATION_SCHEMA,master,tempdb,msdb` | Names that are never anonymized (comma-separated) |
| `ANONYMIZE_NUMBERS` | `false` | Default for the "anonymize numeric literals" option |
| `ANONYMIZE_ALIASES` | `true` | Default for the "anonymize table aliases" option |
| `ENABLE_SQLGLOT_CHECK` | `true` if sqlglot is installed | Parse sanity check (warns, never blocks) |

## Command line

```bash
python -m sqlanon anonymize in.sql --out anon.sql --mapping map.json
python -m sqlanon deanonymize ai.sql --mapping map.json --out restored.sql
```

Other options: `--extend old_map.json` shares placeholders with an earlier script,
`--numbers`, `--keep-aliases`, `--allow Name1,Name2`, and `--encoding` (de-anonymize output).

## How it works

- `sqlanon/` is the core library. It is pure Python with no Flask imports, so it can be reused
  by another front end. The API is `strip_comments`, `anonymize` and `deanonymize`.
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
pytest
```

`tests/fixtures/*.sql` contains realistic scripts: joins, multi-part names, comments, strings,
procedures, temp tables, CTEs and windows, MERGE, APPLY/PIVOT, hints, dynamic SQL, GO
batches and SQLCMD, columns named like built-ins, a cursor and system views, and a UTF-16 LE
file with BOM.
`tests/fixtures/collision.sql.txt` already contains a placeholder and must be refused.

## Roadmap

- Milestone 3 (batch mode, not built yet): several files or a `.zip` anonymized with one
  shared mapping. The core already supports this through `existing_mapping`.
