"""De-anonymization: put original names and values back into AI-returned SQL."""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from . import keywords as kw
from .classify import classify
from .lexer import IDENT_TYPES, Token, TokenType, ident_name, string_parts, tokenize
from .mapping import PREFIXES, Mapping, MappingEntry, parse_case
from .sqlcmd import split_sqlcmd, sqlcmd_arg_name

_P = "|".join(sorted(PREFIXES, key=len, reverse=True))
# Looks like a placeholder but is not exactly one: tbl_001, tbl0001, TBL_0001x, ...
NEAR_MISS_RE = re.compile(rf"(?i)^[@#]*(?:{_P})(?:_\d+|\d{{3,}})\w*$")
EMBEDDED_RE = re.compile(rf"(?i)(?<![A-Za-z0-9])(?:{_P})_\d+")
# A whole placeholder inside comment text, with its sigil: [tbl_0001], 'str_0002', @v_0003, #tmp_1.
COMMENT_PH_RE = re.compile(rf"(?i)(?<![A-Za-z0-9_@#])(?:@|##|#)?(?:{_P})_\d+(?![A-Za-z0-9_])")


@dataclass
class Location:
    line: int
    col: int
    text: str


@dataclass
class DeanonymizeReport:
    near_misses: list[Location] = field(default_factory=list)
    unknown_identifiers: list[str] = field(default_factory=list)
    unused_placeholders: list[str] = field(default_factory=list)
    ai_comments: list[Location] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    restored_count: int = 0

    @property
    def has_warnings(self) -> bool:
        return bool(self.near_misses or self.warnings)


@dataclass
class DeanonymizeResult:
    restored_sql: str
    report: DeanonymizeReport


def _variant(entry: MappingEntry, k: int) -> str:
    if entry.variants and 0 <= k < len(entry.variants):
        return entry.variants[k]
    return entry.original


def _lookup(mapping: Mapping, text: str) -> tuple[MappingEntry, int] | None:
    parsed = parse_case(text)
    if parsed is None:
        return None
    entry = mapping.by_placeholder(parsed[0])
    return (entry, parsed[1]) if entry is not None else None


def deanonymize(sql: str, mapping: Mapping) -> DeanonymizeResult:
    tokens = tokenize(sql)
    decisions = classify(tokens, frozenset(a.lower() for a in mapping.options.get(
        "allowlist", kw.DEFAULT_ALLOWLIST))).decisions
    report = DeanonymizeReport()
    used: set[str] = set()
    unknown: dict[str, None] = {}
    newline = {"lf": "\n", "crlf": "\r\n"}.get(mapping.newline or "")
    out: list[str] = []

    def near(t: Token, text: str) -> None:
        report.near_misses.append(Location(t.line, t.col, text))

    for i, t in enumerate(tokens):
        text = t.text
        if t.type == TokenType.NEWLINE and newline is not None:
            text = newline
        elif t.type in IDENT_TYPES or t.type in (TokenType.VARIABLE, TokenType.TEMP_TABLE):
            name = ident_name(t)
            hit = _lookup(mapping, name)
            if hit is not None and hit[0].category in ("identifier", "number"):
                entry, k = hit
                used.add(entry.placeholder)
                report.restored_count += 1
                text = _restore_ident(t, entry, k)
            elif hit is not None:  # a string placeholder used as an identifier
                used.add(hit[0].placeholder)
                near(t, name)
                report.warnings.append(
                    f"Line {t.line}: string placeholder {hit[0].placeholder} appears without "
                    "quotes; it was left unchanged."
                )
            elif NEAR_MISS_RE.match(name):
                near(t, name)
            else:
                d = decisions.get(i)
                known = (d is not None and d.keep) or (
                    t.type == TokenType.WORD and t.text.upper() in kw.KNOWN_VOCABULARY
                )
                if not known:
                    unknown.setdefault(name, None)
        elif t.type == TokenType.STRING:
            prefix, body = string_parts(t)
            hit = _lookup(mapping, body)
            if hit is not None and hit[0].category == "string":
                entry = hit[0]
                used.add(entry.placeholder)
                report.restored_count += 1
                if not prefix and entry.n_prefix:
                    prefix = "N"
                text = f"{prefix}'{entry.original}'"
            elif hit is not None:
                used.add(hit[0].placeholder)
                near(t, body)
                report.warnings.append(
                    f"Line {t.line}: identifier placeholder {hit[0].placeholder} appears inside "
                    "quotes; it was left unchanged."
                )
            elif NEAR_MISS_RE.match(body) or EMBEDDED_RE.search(body):
                near(t, t.text)
        elif t.type == TokenType.SQLCMD:
            pieces = split_sqlcmd(t.text)
            new: list[str] = []
            for piece, is_arg in pieces:
                if is_arg:
                    name, quoted = sqlcmd_arg_name(piece)
                    hit = _lookup(mapping, name)
                    if hit is not None and hit[0].category == "identifier":
                        used.add(hit[0].placeholder)
                        report.restored_count += 1
                        orig = _variant(hit[0], hit[1])
                        piece = '"' + orig.replace('"', '""') + '"' if quoted else orig
                new.append(piece)
            text = "".join(new)
        elif t.is_comment:
            report.ai_comments.append(Location(t.line, t.col, t.text[:80]))
            text = _restore_comment(t, mapping, used, report)
        out.append(text)

    report.unknown_identifiers = list(unknown)
    report.unused_placeholders = [e.placeholder for e in mapping.entries if e.placeholder not in used]
    return DeanonymizeResult("".join(out), report)


def _restore_comment(t: Token, mapping: Mapping, used: set[str], report: DeanonymizeReport) -> str:
    """Put real names back in a comment the AI wrote (the restored script stays internal).

    Names are restored as plain text (``Order Details``, not ``[Order Details]``); the
    comment's own brackets or quotes are kept. Fail closed on structure: if a restored value
    would end the comment early (``*/`` in a block comment, a line break in a ``--`` comment),
    the comment is left unchanged and a warning says so.
    """
    restored = 0
    pending: set[str] = set()

    def replace(m: re.Match[str]) -> str:
        nonlocal restored
        hit = _lookup(mapping, m.group(0))
        if hit is None:
            before = t.text[: m.start()]
            line = t.line + before.count("\n")
            col = m.start() - before.rfind("\n") if "\n" in before else t.col + m.start()
            report.near_misses.append(Location(line, col, m.group(0)))
            return m.group(0)
        entry, k = hit
        pending.add(entry.placeholder)
        restored += 1
        return _variant(entry, k) if entry.category == "identifier" else entry.original

    text = COMMENT_PH_RE.sub(replace, t.text)
    if not restored:
        return t.text
    again = tokenize(text) if text.strip() else []
    if len(again) != 1 or again[0].type != t.type:
        report.warnings.append(
            f"Line {t.line}: placeholders in an AI comment were not restored, because a real "
            "name or value would break the comment."
        )
        return t.text
    used.update(pending)
    report.restored_count += restored
    return text


def _restore_ident(t: Token, entry: MappingEntry, k: int) -> str:
    if entry.category == "number":
        return entry.original
    name = _variant(entry, k)
    if t.type == TokenType.BRACKET_IDENT:
        return "[" + name.replace("]", "]]") + "]"
    if t.type == TokenType.QUOTED_IDENT:
        return '"' + name.replace('"', '""') + '"'
    if t.type in (TokenType.VARIABLE, TokenType.TEMP_TABLE):
        return name
    if entry.always_bracketed or entry.needs_brackets:
        return "[" + name.replace("]", "]]") + "]"
    return name
