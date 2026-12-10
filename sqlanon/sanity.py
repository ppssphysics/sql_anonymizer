"""Optional sqlglot sanity check (never blocks; silently skipped when unavailable)."""

from __future__ import annotations

import logging

try:  # pragma: no cover - depends on the environment
    import sqlglot
    from sqlglot.errors import SqlglotError

    HAVE_SQLGLOT = True
except ImportError:  # pragma: no cover
    sqlglot = None  # type: ignore[assignment]
    SqlglotError = Exception  # type: ignore[assignment,misc]
    HAVE_SQLGLOT = False

# sqlglot logs warnings that can quote SQL fragments: never let them reach handlers.
_sqlglot_logger = logging.getLogger("sqlglot")
_sqlglot_logger.setLevel(logging.CRITICAL + 1)
_sqlglot_logger.propagate = False


def _parses(sql: str) -> bool:
    assert sqlglot is not None
    try:
        sqlglot.parse(sql, dialect="tsql", error_level=sqlglot.ErrorLevel.RAISE)
        return True
    except (SqlglotError, RecursionError, ValueError, KeyError, TypeError, AttributeError):
        return False


def sanity_check(original: str, anonymized: str) -> str | None:
    """Return a warning if the original parses but the anonymized SQL does not."""
    if not HAVE_SQLGLOT:
        return None
    if not _parses(original):
        return None
    if _parses(anonymized):
        return None
    return (
        "Sanity check: the original script parses with sqlglot (T-SQL) but the anonymized "
        "one does not. A keyword may have been anonymized; check the result before sending it."
    )
