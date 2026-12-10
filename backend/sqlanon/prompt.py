"""The "Copy with AI instructions" text. Edit the template here, in one place."""

from __future__ import annotations

AI_INSTRUCTIONS = """\
You are optimizing a Microsoft SQL Server (T-SQL) script. All identifiers and string \
values were replaced by placeholders (e.g. tbl_0001, col_0003, 'str_0002'). Keep every \
placeholder EXACTLY as written, including its letter case: do not rename, reformat, \
translate or invent placeholder names. You may add new aliases, CTEs or temp tables. \
Return only the full optimized script in one SQL code block, followed by a short list \
of the changes you made."""


def with_instructions(anonymized_sql: str) -> str:
    return f"{AI_INSTRUCTIONS}\n\n```sql\n{anonymized_sql.rstrip()}\n```\n"
