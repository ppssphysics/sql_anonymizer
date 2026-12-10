"""Comment removal built on the lexer (never on regexes over raw text)."""

from __future__ import annotations

from .lexer import SqlLexError, Token, TokenType, tokenize

_SPACE = TokenType.WHITESPACE


def _would_join(a: Token, b: Token) -> bool:
    """True if writing a.text + b.text would not lex back into exactly a, b."""
    try:
        toks = tokenize(a.text + b.text)
    except SqlLexError:
        return True
    return [(t.type, t.text) for t in toks] != [(a.type, a.text), (b.type, b.text)]


def remove_comment_tokens(tokens: list[Token]) -> list[Token]:
    """Drop comment tokens, inserting a single space where two tokens would join."""
    out: list[Token] = []
    gap = False
    for t in tokens:
        if t.is_comment:
            gap = True
            continue
        if gap and out and not out[-1].is_trivia and not t.is_trivia and _would_join(out[-1], t):
            out.append(Token(_SPACE, " ", t.line, t.col))
        gap = False
        if t.type == _SPACE and out and out[-1].type == _SPACE:
            # "a /*c*/<TAB>" leaves two whitespace runs: merge them into one token
            prev = out.pop()
            t = Token(_SPACE, prev.text + t.text, prev.line, prev.col)
        out.append(t)
    return out


def tidy_whitespace(tokens: list[Token]) -> list[Token]:
    """Strip trailing whitespace on each line and collapse 3+ blank lines into one.

    Works on tokens, so whitespace inside string literals is never touched.
    """
    # 1) drop WHITESPACE tokens that end a line (or the file)
    stripped: list[Token] = []
    for i, t in enumerate(tokens):
        if t.type == _SPACE and (i + 1 == len(tokens) or tokens[i + 1].type == TokenType.NEWLINE):
            continue
        stripped.append(t)
    # 2) collapse runs of newlines
    out: list[Token] = []
    i = 0
    n = len(stripped)
    while i < n:
        t = stripped[i]
        if t.type != TokenType.NEWLINE:
            out.append(t)
            i += 1
            continue
        j = i
        while j < n and stripped[j].type == TokenType.NEWLINE:
            j += 1
        run = stripped[i:j]
        at_start = not out
        blank_lines = len(run) if at_start else len(run) - 1
        if blank_lines >= 3:
            run = run[:1] if at_start else run[:2]
        out.extend(run)
        i = j
    return out


def strip_comment_tokens(tokens: list[Token]) -> list[Token]:
    return tidy_whitespace(remove_comment_tokens(tokens))


def strip_comments(sql: str) -> str:
    """Remove every line and block comment from ``sql``.

    Keeps the newline that ended a line comment, replaces a block comment by a
    single space when the neighbouring tokens would otherwise join, strips
    trailing whitespace on each line and collapses 3+ consecutive blank lines
    into one. Optimizer hints are not comments and are kept.
    """
    return "".join(t.text for t in strip_comment_tokens(tokenize(sql)))
