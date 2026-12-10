"""sqlanon: anonymize T-SQL scripts before sending them to an AI, and restore them.

Pure Python, no web framework imports. Public API:

    strip_comments(sql) -> str
    anonymize(sql, *, existing_mapping=None, options=None) -> AnonymizeResult
    deanonymize(sql, mapping) -> DeanonymizeResult
"""

from .anonymize import (
    AdjacentTokenError,
    AnonymizeOptions,
    AnonymizeResult,
    AnonymizeStats,
    KeptWord,
    PlaceholderCollisionError,
    anonymize,
)
from .comments import strip_comments
from .deanonymize import DeanonymizeReport, DeanonymizeResult, deanonymize
from .encoding import DecodedText, DecodeError, decode_sql_bytes
from .leakcheck import LeakFinding, LeakReport, check_leaks
from .lexer import SqlLexError, Token, TokenType, tokenize
from .mapping import Mapping, MappingEntry, MappingError
from .prompt import AI_INSTRUCTIONS, with_instructions

__all__ = [
    "AdjacentTokenError",
    "AI_INSTRUCTIONS",
    "AnonymizeOptions",
    "AnonymizeResult",
    "AnonymizeStats",
    "DeanonymizeReport",
    "DeanonymizeResult",
    "DecodeError",
    "DecodedText",
    "KeptWord",
    "LeakFinding",
    "LeakReport",
    "Mapping",
    "MappingEntry",
    "MappingError",
    "PlaceholderCollisionError",
    "SqlLexError",
    "Token",
    "TokenType",
    "anonymize",
    "check_leaks",
    "deanonymize",
    "decode_sql_bytes",
    "strip_comments",
    "tokenize",
    "with_instructions",
]
