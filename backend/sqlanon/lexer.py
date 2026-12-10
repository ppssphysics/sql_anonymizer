"""Lossless, hand-written T-SQL tokenizer.

Invariant: ``"".join(t.text for t in tokenize(sql)) == sql`` for every input
that does not raise :class:`SqlLexError`.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from enum import Enum


class TokenType(str, Enum):
    WHITESPACE = "WHITESPACE"
    NEWLINE = "NEWLINE"
    LINE_COMMENT = "LINE_COMMENT"
    BLOCK_COMMENT = "BLOCK_COMMENT"
    STRING = "STRING"
    NUMBER = "NUMBER"
    WORD = "WORD"
    BRACKET_IDENT = "BRACKET_IDENT"
    QUOTED_IDENT = "QUOTED_IDENT"
    VARIABLE = "VARIABLE"
    SYSTEM_VARIABLE = "SYSTEM_VARIABLE"
    TEMP_TABLE = "TEMP_TABLE"
    OPERATOR = "OPERATOR"
    PUNCT = "PUNCT"
    BATCH_SEP = "BATCH_SEP"
    SQLCMD = "SQLCMD"


@dataclass(frozen=True, slots=True)
class Token:
    type: TokenType
    text: str
    line: int  # 1-based
    col: int  # 1-based

    @property
    def is_trivia(self) -> bool:
        return self.type in (TokenType.WHITESPACE, TokenType.NEWLINE)

    @property
    def is_comment(self) -> bool:
        return self.type in (TokenType.LINE_COMMENT, TokenType.BLOCK_COMMENT)


class SqlLexError(ValueError):
    """Raised for input the lexer refuses to guess about (unterminated constructs).

    The message never contains SQL content, only positions.
    """

    def __init__(self, message: str, line: int, col: int) -> None:
        super().__init__(f"{message} (line {line}, column {col})")
        self.line = line
        self.col = col


IDENT_TYPES = frozenset(
    {TokenType.WORD, TokenType.BRACKET_IDENT, TokenType.QUOTED_IDENT}
)

_MULTI_OPS = (
    "<>", "!=", "!<", "!>", "<=", ">=", "::",
    "+=", "-=", "*=", "/=", "%=", "&=", "^=", "|=",
)
_PUNCT = frozenset(".,();")
_GO_RE = re.compile(r"(?i)GO(?:[ \t]+\d+)?(?=[ \t]*(?:--[^\r\n]*)?(?:\r\n|\r|\n|$))")
_EXP_RE = re.compile(r"[eE][+-]?\d+")
_HEX_RE = re.compile(r"0[xX][0-9A-Fa-f]*")
_DEC_RE = re.compile(r"(?:\d+\.?\d*|\.\d+)")
_MONEY_RE = re.compile(r"\$[+-]?(?:\d+\.?\d*|\.\d+)")


def _is_ident_start(ch: str) -> bool:
    return ch.isalpha() or ch == "_"


def _is_ident_char(ch: str) -> bool:
    return ch.isalnum() or ch in "_@#$"


class _Lexer:
    def __init__(self, sql: str) -> None:
        self.s = sql
        self.n = len(sql)
        self.pos = 0
        self.line = 1
        self.col = 1
        self.tokens: list[Token] = []
        # True while only whitespace has been seen since the last newline.
        self.at_line_start = True

    # -- helpers -----------------------------------------------------------
    def _emit(self, ttype: TokenType, end: int) -> None:
        text = self.s[self.pos:end]
        self.tokens.append(Token(ttype, text, self.line, self.col))
        # advance line/col over text
        nl = 0
        last_nl = -1
        i = 0
        while i < len(text):
            c = text[i]
            if c == "\r":
                if i + 1 < len(text) and text[i + 1] == "\n":
                    i += 1
                nl += 1
                last_nl = i
            elif c == "\n":
                nl += 1
                last_nl = i
            i += 1
        if nl:
            self.line += nl
            self.col = len(text) - last_nl
        else:
            self.col += len(text)
        self.pos = end
        if ttype == TokenType.NEWLINE:
            self.at_line_start = True
        elif ttype != TokenType.WHITESPACE:
            self.at_line_start = False

    def _error(self, what: str) -> SqlLexError:
        return SqlLexError(f"Unterminated {what}", self.line, self.col)

    def _peek(self, k: int = 0) -> str:
        i = self.pos + k
        return self.s[i] if i < self.n else ""

    def _scan_delimited(self, start: int, close: str, what: str) -> int:
        """Return end index (exclusive) of a construct closed by ``close``
        where a doubled ``close`` is an escape."""
        i = start
        s, n = self.s, self.n
        while True:
            j = s.find(close, i)
            if j < 0:
                raise self._error(what)
            if j + 1 < n and s[j + 1] == close:
                i = j + 2
                continue
            return j + 1

    # -- main loop -----------------------------------------------------------
    def run(self) -> list[Token]:
        s = self.s
        while self.pos < self.n:
            c = s[self.pos]
            c1 = self._peek(1)
            if c == "\r":
                self._emit(TokenType.NEWLINE, self.pos + (2 if c1 == "\n" else 1))
            elif c == "\n":
                self._emit(TokenType.NEWLINE, self.pos + 1)
            elif c.isspace():
                j = self.pos + 1
                while j < self.n and s[j].isspace() and s[j] not in "\r\n":
                    j += 1
                self._emit(TokenType.WHITESPACE, j)
            elif c == "-" and c1 == "-":
                j = self.pos + 2
                while j < self.n and s[j] not in "\r\n":
                    j += 1
                self._emit(TokenType.LINE_COMMENT, j)
            elif c == "/" and c1 == "*":
                self._emit(TokenType.BLOCK_COMMENT, self._scan_block_comment())
            elif c == "'":
                self._emit(TokenType.STRING, self._scan_delimited(self.pos + 1, "'", "string literal"))
            elif c in "Nn" and c1 == "'":
                self._emit(TokenType.STRING, self._scan_delimited(self.pos + 2, "'", "string literal"))
            elif c == "[":
                self._emit(
                    TokenType.BRACKET_IDENT,
                    self._scan_delimited(self.pos + 1, "]", "bracketed identifier"),
                )
            elif c == '"':
                self._emit(
                    TokenType.QUOTED_IDENT,
                    self._scan_delimited(self.pos + 1, '"', "quoted identifier"),
                )
            elif c == ":" and self.at_line_start and c1 != ":":
                j = self.pos
                while j < self.n and s[j] not in "\r\n":
                    j += 1
                self._emit(TokenType.SQLCMD, j)
            elif c == "@":
                if c1 == "@":
                    j = self._scan_ident_tail(self.pos + 2)
                    self._emit(TokenType.SYSTEM_VARIABLE, j)
                else:
                    j = self._scan_ident_tail(self.pos + 1)
                    self._emit(TokenType.VARIABLE if j > self.pos + 1 else TokenType.OPERATOR, j)
            elif c == "#":
                start = self.pos + (2 if c1 == "#" else 1)
                j = self._scan_ident_tail(start)
                self._emit(TokenType.TEMP_TABLE if j > start else TokenType.OPERATOR, j)
            elif c.isdigit() or (c == "." and c1.isdigit()):
                self._emit(TokenType.NUMBER, self._scan_number())
            elif c == "$" and (c1.isdigit() or c1 in "+-." ) and _MONEY_RE.match(s, self.pos):
                m = _MONEY_RE.match(s, self.pos)
                assert m is not None
                self._emit(TokenType.NUMBER, m.end())
            elif c == "$" and _is_ident_start(c1):
                # pseudo-columns: $action, $IDENTITY, $ROWGUID, $PARTITION ...
                self._emit(TokenType.WORD, self._scan_ident_tail(self.pos + 1))
            elif _is_ident_start(c):
                if self.at_line_start:
                    m = _GO_RE.match(s, self.pos)
                    if m and not _is_ident_char(s[m.end()] if m.end() < self.n else " "):
                        self._emit(TokenType.BATCH_SEP, m.end())
                        continue
                self._emit(TokenType.WORD, self._scan_ident_tail(self.pos + 1))
            else:
                for op in _MULTI_OPS:
                    if s.startswith(op, self.pos):
                        self._emit(TokenType.OPERATOR, self.pos + len(op))
                        break
                else:
                    self._emit(
                        TokenType.PUNCT if c in _PUNCT else TokenType.OPERATOR, self.pos + 1
                    )
        return self.tokens

    def _scan_ident_tail(self, j: int) -> int:
        while j < self.n and _is_ident_char(self.s[j]):
            j += 1
        return j

    def _scan_block_comment(self) -> int:
        s, n = self.s, self.n
        depth = 0
        j = self.pos
        while j < n:
            if s.startswith("/*", j):
                depth += 1
                j += 2
            elif s.startswith("*/", j):
                depth -= 1
                j += 2
                if depth == 0:
                    return j
            else:
                j += 1
        raise self._error("block comment")

    def _scan_number(self) -> int:
        s = self.s
        m = _HEX_RE.match(s, self.pos)
        if m:
            return m.end()
        m = _DEC_RE.match(s, self.pos)
        assert m is not None
        j = m.end()
        e = _EXP_RE.match(s, j)
        return e.end() if e else j


def tokenize(sql: str) -> list[Token]:
    """Tokenize T-SQL losslessly. Raises :class:`SqlLexError` on unterminated
    strings, bracketed/quoted identifiers or block comments."""
    return _Lexer(sql).run()


def significant(tokens: list[Token]) -> list[int]:
    """Indices of tokens that are not whitespace, newlines or comments."""
    return [i for i, t in enumerate(tokens) if not t.is_trivia and not t.is_comment]


def ident_name(tok: Token) -> str:
    """The identifier's name without quoting (escapes resolved)."""
    if tok.type == TokenType.BRACKET_IDENT:
        return tok.text[1:-1].replace("]]", "]")
    if tok.type == TokenType.QUOTED_IDENT:
        return tok.text[1:-1].replace('""', '"')
    return tok.text


def string_parts(tok: Token) -> tuple[str, str]:
    """Split a STRING token into (prefix, raw_body). raw_body keeps '' escapes."""
    if tok.text[0] in "Nn":
        return tok.text[0], tok.text[2:-1]
    return "", tok.text[1:-1]
