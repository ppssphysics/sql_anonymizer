"""Splitting of SQLCMD lines (":setvar Name Value") into directive and arguments."""

from __future__ import annotations

import re

_SQLCMD_RE = re.compile(r"^(:[A-Za-z]+)(.*)$", re.S)
_SQLCMD_ARG_RE = re.compile(r'(\s+)|("(?:[^"]|"")*"|[^\s"]+)')


def split_sqlcmd(text: str) -> list[tuple[str, bool]]:
    """Split a SQLCMD line into (piece, is_argument) pieces; joining gives text back."""
    m = _SQLCMD_RE.match(text)
    if m is None:
        return [(text, False)]
    pieces: list[tuple[str, bool]] = [(m.group(1), False)]
    rest = m.group(2)
    pos = 0
    for am in _SQLCMD_ARG_RE.finditer(rest):
        if am.start() != pos:  # unbalanced quote etc.: treat remaining text as one argument
            break
        if am.group(1):
            pieces.append((am.group(1), False))
        else:
            pieces.append((am.group(2), True))
        pos = am.end()
    if pos < len(rest):
        pieces.append((rest[pos:], True))
    return pieces


def sqlcmd_arg_name(arg: str) -> tuple[str, bool]:
    """(name, was_double_quoted)."""
    if len(arg) >= 2 and arg[0] == '"' and arg[-1] == '"':
        return arg[1:-1].replace('""', '"'), True
    return arg, False
