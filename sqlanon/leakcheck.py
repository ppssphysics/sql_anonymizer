"""Post-anonymization leak scan: an independent safety net over the output text."""

from __future__ import annotations

from dataclasses import dataclass, field

from .classify import classify
from .lexer import IDENT_TYPES, Token, TokenType, ident_name, string_parts, tokenize
from .mapping import Mapping, MappingEntry, parse_case
from .sqlcmd import split_sqlcmd, sqlcmd_arg_name

SUBSTRING_MIN_LEN = 4  # "names longer than 3 characters are also checked as substrings"


@dataclass
class LeakFinding:
    line: int
    col: int
    placeholder: str  # placeholder of the leaked original (safe to log)
    original: str  # shown only in the user's own browser, never logged
    reason: str  # "exact" | "substring"


@dataclass
class LeakReport:
    ok: bool = True
    findings: list[LeakFinding] = field(default_factory=list)

    def summary(self) -> str:
        """Log-safe one-line summary (no original values)."""
        if self.ok:
            return "no leaks"
        return f"{len(self.findings)} potential leak(s)"


def _bare(name: str) -> str:
    return name.lstrip("@#")


def _is_placeholder(text: str, mapping: Mapping) -> bool:
    parsed = parse_case(text)
    return parsed is not None and mapping.by_placeholder(parsed[0]) is not None


def check_leaks(
    anonymized_sql: str, mapping: Mapping, allowlist: frozenset[str] | None = None
) -> LeakReport:
    tokens = tokenize(anonymized_sql)
    decisions = classify(tokens, allowlist).decisions

    exact_idents: dict[str, MappingEntry] = {}
    exact_strings: dict[str, MappingEntry] = {}
    long_values: list[tuple[str, MappingEntry]] = []
    for e in mapping.entries:
        if e.category == "identifier":
            for v in e.variants or [e.original]:
                exact_idents.setdefault(v.casefold(), e)
                exact_idents.setdefault(_bare(v).casefold(), e)
            value = _bare(e.original)
        elif e.category == "string":
            exact_strings.setdefault(e.original, e)
            value = e.original.replace("''", "'")
        else:
            continue
        if len(value) >= SUBSTRING_MIN_LEN:
            long_values.append((value.casefold(), e))

    report = LeakReport()

    def flag(t: Token, e: MappingEntry, reason: str) -> None:
        report.findings.append(LeakFinding(t.line, t.col, e.placeholder, e.original, reason))

    def substring_scan(t: Token, text: str) -> None:
        low = text.casefold()
        for value, e in long_values:
            if value in low:
                flag(t, e, "substring")
                return

    for i, t in enumerate(tokens):
        if t.type in IDENT_TYPES or t.type in (TokenType.VARIABLE, TokenType.TEMP_TABLE):
            name = ident_name(t)
            if _is_placeholder(name, mapping):
                continue
            d = decisions.get(i)
            if d is not None and d.keep:
                # Kept by keyword rules in *this* context: legitimately a keyword
                # even if a mapped name is spelled the same (e.g. [Date] vs DATE).
                continue
            e = exact_idents.get(name.casefold()) or exact_idents.get(_bare(name).casefold())
            if e is not None:
                flag(t, e, "exact")
                continue
            substring_scan(t, name)
        elif t.type == TokenType.STRING:
            _, body = string_parts(t)
            if _is_placeholder(body, mapping):
                continue
            e = exact_strings.get(body)
            if e is not None:
                flag(t, e, "exact")
                continue
            substring_scan(t, body)
        elif t.type == TokenType.SQLCMD:
            for piece, is_arg in split_sqlcmd(t.text):
                name = sqlcmd_arg_name(piece)[0]
                if not is_arg or _is_placeholder(name, mapping):
                    continue  # the directive (:setvar) is a keyword
                e = exact_idents.get(name.casefold())
                if e is not None:
                    flag(t, e, "exact")
                    break
                substring_scan(t, name)
        elif t.is_comment:  # anonymize() strips comments; checked in case one slipped in
            substring_scan(t, t.text)

    report.ok = not report.findings
    return report
