"""Anonymization: comment removal, classification, placeholder substitution."""

from __future__ import annotations

import hashlib
from collections import Counter
from dataclasses import dataclass, field

from . import keywords as kw
from .classify import classify
from .comments import strip_comments
from .leakcheck import LeakReport, check_leaks
from .lexer import IDENT_TYPES, SqlLexError, Token, TokenType, ident_name, string_parts, tokenize
from .mapping import (
    PLACEHOLDER_NAME_RE,
    Mapping,
    MappingEntry,
    max_case_variants,
    needs_brackets,
    prefix_for_kinds,
    render_case,
)
from .sanity import sanity_check
from .sqlcmd import split_sqlcmd, sqlcmd_arg_name


class AdjacentTokenError(ValueError):
    """Two tokens are written without a separator in a way placeholders would merge."""

    def __init__(self, line: int, col: int) -> None:
        super().__init__(
            f"Cannot anonymize safely: at line {line}, column {col} two tokens are written without a "
            "space between them (for example 0x1FName), so a placeholder would merge with its "
            "neighbour. Add a space there and try again."
        )
        self.line = line
        self.col = col


class PlaceholderCollisionError(ValueError):
    """The input already contains a token that looks like one of our placeholders."""

    def __init__(self, line: int, col: int) -> None:
        super().__init__(
            f"The input already contains a placeholder-like name at line {line}, column {col} "
            "(pattern prefix_0001 such as tbl_0001 or col_12). It may have been anonymized "
            "already. Rename that identifier or start from the original script."
        )
        self.line = line
        self.col = col


@dataclass
class AnonymizeOptions:
    anonymize_numbers: bool = False
    anonymize_aliases: bool = True
    allowlist: tuple[str, ...] = kw.DEFAULT_ALLOWLIST
    sqlglot_check: bool = True

    def allowlist_set(self) -> frozenset[str]:
        return frozenset(a.strip().lower() for a in self.allowlist if a.strip())


@dataclass
class KeptWord:
    word: str
    reason: str
    count: int


@dataclass
class AnonymizeStats:
    placeholders_by_prefix: dict[str, int] = field(default_factory=dict)
    original_chars: int = 0
    stripped_chars: int = 0
    anonymized_chars: int = 0
    lossy_case_variants: int = 0


@dataclass
class AnonymizeResult:
    anonymized_sql: str
    mapping: Mapping
    stats: AnonymizeStats
    kept_words: list[KeptWord]
    leak_report: LeakReport
    stripped_sql: str
    warnings: list[str] = field(default_factory=list)


# ------------------------------------------------------------------ helpers
def detect_newline(text: str) -> str | None:
    crlf = text.count("\r\n")
    lf = text.count("\n") - crlf
    cr = text.count("\r") - crlf
    if cr:
        return None
    if crlf and not lf:
        return "crlf"
    if lf and not crlf:
        return "lf"
    return None if (crlf and lf) else "lf"


@dataclass
class _Occ:
    """One occurrence of a value to anonymize."""

    index: int  # token index
    key: str
    category: str
    original: str  # canonical original (name / body / number)
    exact: str  # exact spelling of this occurrence
    token_text: str
    kind: str
    sigil: str  # "@", "#", "##" or ""
    style: str  # "bare" | "bracket" | "dquote" | "string" | "number" | "sqlcmd"
    prefix_hint: str | None = None  # fixed prefix for variables / temp tables
    string_prefix: str = ""  # N for N'..'
    sub: int = -1  # sqlcmd piece index


_WORDLIKE = frozenset({TokenType.WORD, TokenType.NUMBER, TokenType.VARIABLE, TokenType.TEMP_TABLE,
                       TokenType.SYSTEM_VARIABLE, TokenType.BATCH_SEP})


def _glued(tokens: list[Token], i: int) -> bool:
    """True if token i touches a word-like token (a placeholder there would merge with it)."""
    return (i > 0 and tokens[i - 1].type in _WORDLIKE) or (
        i + 1 < len(tokens) and tokens[i + 1].type in _WORDLIKE
    )


def _check_relex(tokens: list[Token], out: list[str]) -> None:
    """The rendered output must lex back into exactly the rendered token boundaries."""
    relexed = tokenize("".join(out))
    for k, (t, text) in enumerate(zip(tokens, out)):
        if k >= len(relexed) or relexed[k].text != text:
            raise AdjacentTokenError(t.line, t.col)
    if len(relexed) != len(tokens):
        last = tokens[-1]
        raise AdjacentTokenError(last.line, last.col)


def _check_collisions(tokens: list[Token]) -> None:
    for t in tokens:
        candidates: list[str] = []
        if t.type in IDENT_TYPES:
            candidates.append(ident_name(t))
        elif t.type == TokenType.VARIABLE:
            candidates.append(t.text[1:])
        elif t.type == TokenType.TEMP_TABLE:
            candidates.append(t.text.lstrip("#"))
        elif t.type == TokenType.STRING:
            candidates.append(string_parts(t)[1])
        elif t.type == TokenType.SQLCMD:
            for piece, is_arg in split_sqlcmd(t.text):
                if is_arg:
                    candidates.append(sqlcmd_arg_name(piece)[0])
        if any(PLACEHOLDER_NAME_RE.match(c) for c in candidates):
            raise PlaceholderCollisionError(t.line, t.col)


def _collect(
    tokens: list[Token], options: AnonymizeOptions
) -> tuple[list[_Occ], Counter[tuple[str, str]]]:
    cls = classify(tokens, options.allowlist_set())
    occs: list[_Occ] = []
    kept: Counter[tuple[str, str]] = Counter()
    for i, t in enumerate(tokens):
        if t.type in IDENT_TYPES or t.type in (TokenType.VARIABLE, TokenType.TEMP_TABLE):
            d = cls.decisions.get(i)
            if d is None:  # not reached by the classifier: fail closed
                kind = "object"
            elif d.keep:
                word = t.text.upper() if t.type == TokenType.WORD and d.reason not in (
                    "allowlist", "system") else ident_name(t)
                kept[(word, d.reason or "keyword")] += 1
                continue
            else:
                kind = d.kind or "object"
            if t.type == TokenType.VARIABLE:
                occs.append(_Occ(i, "v:" + t.text.casefold(), "identifier", t.text, t.text,
                                 t.text, kind, "@", "bare", prefix_hint="v"))
            elif t.type == TokenType.TEMP_TABLE:
                glob = t.text.startswith("##")
                occs.append(_Occ(i, "t:" + t.text.casefold(), "identifier", t.text, t.text,
                                 t.text, "global_temp_table" if glob else "temp_table",
                                 "##" if glob else "#", "bare",
                                 prefix_hint="gtmp" if glob else "tmp"))
            else:
                name = ident_name(t)
                style = {TokenType.WORD: "bare", TokenType.BRACKET_IDENT: "bracket",
                         TokenType.QUOTED_IDENT: "dquote"}[t.type]
                occs.append(_Occ(i, "i:" + name.casefold(), "identifier", name, name,
                                 t.text, kind, "", style))
        elif t.type == TokenType.STRING:
            prefix, body = string_parts(t)
            if i in cls.keep_strings or not any(c.isalnum() for c in body):
                continue  # USE HINT names and punctuation-only strings ('', ',', '.') carry no data
            occs.append(_Occ(i, "s:" + body, "string", body, body, t.text, "string", "",
                             "string", prefix_hint="str", string_prefix=prefix))
        elif t.type == TokenType.NUMBER:
            if options.anonymize_numbers and i not in cls.type_numbers and not _glued(tokens, i):
                occs.append(_Occ(i, "n:" + t.text, "number", t.text, t.text, t.text, "number",
                                 "", "number", prefix_hint="num"))
        elif t.type == TokenType.SQLCMD:
            for sub, (piece, is_arg) in enumerate(split_sqlcmd(t.text)):
                if not is_arg:
                    continue
                name, quoted = sqlcmd_arg_name(piece)
                if name.lower() in kw.SQLCMD_KEYWORDS or not name:
                    continue
                occs.append(_Occ(i, "i:" + name.casefold(), "identifier", name, name, piece,
                                 "sqlcmd", "", "dquote" if quoted else "sqlcmd", sub=sub))
        elif t.type == TokenType.WORD:  # pragma: no cover - WORD is in IDENT_TYPES
            pass
    return occs, kept


def anonymize(
    sql: str,
    *,
    existing_mapping: Mapping | None = None,
    options: AnonymizeOptions | None = None,
) -> AnonymizeResult:
    """Strip comments and replace every sensitive identifier and literal.

    Raises :class:`SqlLexError` for unterminated constructs,
    :class:`PlaceholderCollisionError` if the input already contains placeholders and
    :class:`AdjacentTokenError` if a placeholder would merge with a neighbouring token.
    """
    options = options or AnonymizeOptions()
    stripped = strip_comments(sql)
    tokens = tokenize(stripped)
    _check_collisions(tokens)
    occs, kept = _collect(tokens, options)

    mapping = existing_mapping.copy() if existing_mapping is not None else Mapping()
    if existing_mapping is None:
        mapping.source_sha256 = hashlib.sha256(stripped.encode("utf-8")).hexdigest()
        mapping.options = {
            "anonymize_numbers": options.anonymize_numbers,
            "anonymize_aliases": options.anonymize_aliases,
            "allowlist": list(options.allowlist),
        }
        mapping.newline = detect_newline(stripped)

    # kinds per key in order of appearance
    kinds_by_key: dict[str, list[str]] = {}
    for o in occs:
        ks = kinds_by_key.setdefault(o.key, [])
        if o.kind not in ks:
            ks.append(o.kind)

    # optional: keep pure table aliases
    keep_keys: set[str] = set()
    if not options.anonymize_aliases:
        for key, ks in kinds_by_key.items():
            if "alias" in ks and set(ks) <= {"alias", "qualifier"} and mapping.get(key) is None:
                keep_keys.add(key)

    # per-key occurrence statistics
    bare_seen: set[str] = set()
    non_bracket_seen: set[str] = set()
    non_n_seen: set[str] = set()
    for o in occs:
        if o.style in ("bare", "sqlcmd"):
            bare_seen.add(o.key)
        if o.style != "bracket":
            non_bracket_seen.add(o.key)
        if o.category == "string" and not o.string_prefix:
            non_n_seen.add(o.key)

    stats = AnonymizeStats(original_chars=len(sql), stripped_chars=len(stripped))
    out = [t.text for t in tokens]
    sqlcmd_pieces: dict[int, list[str]] = {}
    seen_new: set[str] = set()

    for o in occs:
        if o.key in keep_keys:
            kept[(o.exact, "alias (option)")] += 1
            continue
        entry = mapping.get(o.key)
        if entry is None:
            prefix = o.prefix_hint or prefix_for_kinds(kinds_by_key[o.key])
            entry = mapping.add(
                MappingEntry(
                    placeholder=mapping.new_placeholder(prefix, o.sigil),
                    original=o.original,
                    original_token=o.token_text,
                    kinds=[],
                    category=o.category,
                    variants=[o.original] if o.category == "identifier" else [],
                    always_bracketed=True,
                    needs_brackets=False,
                    n_prefix=False,
                )
            )
            seen_new.add(o.key)
        _update_entry(entry, o, o.key in seen_new, bare_seen, non_bracket_seen, non_n_seen)
        out_text, lossy = _render(entry, o)
        stats.lossy_case_variants += lossy
        if o.style == "sqlcmd" or (o.sub >= 0):
            pieces = sqlcmd_pieces.setdefault(o.index, [p for p, _ in split_sqlcmd(tokens[o.index].text)])
            pieces[o.sub] = out_text
            out[o.index] = "".join(pieces)
        else:
            out[o.index] = out_text

    _check_relex(tokens, out)
    anonymized = "".join(out)
    prefix_counts: Counter[str] = Counter()
    for e in mapping.entries:
        prefix_counts[e.placeholder.lstrip("@#").split("_")[0]] += 1
    stats.placeholders_by_prefix = dict(sorted(prefix_counts.items()))
    stats.anonymized_chars = len(anonymized)

    merged: dict[str, tuple[set[str], int]] = {}
    for (w, r), c in kept.items():
        reasons, total = merged.get(w, (set(), 0))
        merged[w] = (reasons | {r}, total + c)
    kept_words = [KeptWord(w, ", ".join(sorted(rs)), c) for w, (rs, c) in sorted(merged.items())]
    allow = options.allowlist_set()
    try:
        leak = check_leaks(anonymized, mapping, allow)
    except SqlLexError:
        leak = LeakReport(ok=False)
    warnings: list[str] = []
    if stats.lossy_case_variants:
        warnings.append(
            f"{stats.lossy_case_variants} identifier occurrence(s) use a rare letter-case "
            "variant; they will be restored with the first-seen spelling."
        )
    if options.sqlglot_check:
        msg = sanity_check(stripped, anonymized)
        if msg:
            warnings.append(msg)
    return AnonymizeResult(anonymized, mapping, stats, kept_words, leak, stripped, warnings)


def _update_entry(
    entry: MappingEntry,
    o: _Occ,
    is_new: bool,
    bare_seen: set[str],
    non_bracket_seen: set[str],
    non_n_seen: set[str],
) -> None:
    entry.occurrences += 1
    if o.kind not in entry.kinds:
        entry.kinds.append(o.kind)
    if o.category == "identifier":
        if o.exact not in entry.variants:
            entry.variants.append(o.exact)
        if o.key in non_bracket_seen:
            entry.always_bracketed = False
        entry.needs_brackets = needs_brackets(entry.original) and (
            o.key not in bare_seen and (is_new or entry.needs_brackets)
        )
    elif o.category == "string":
        entry.n_prefix = (o.key not in non_n_seen) and (is_new or entry.n_prefix) and any(
            ord(c) > 127 for c in entry.original
        )


def _render(entry: MappingEntry, o: _Occ) -> tuple[str, int]:
    """Text replacing one occurrence; second item is 1 if the case variant is lossy."""
    if o.category == "string":
        return f"{o.string_prefix}'{entry.placeholder}'", 0
    if o.category == "number":
        return entry.placeholder, 0
    variant = entry.variants.index(o.exact) if o.exact in entry.variants else 0
    letters = entry.placeholder.lstrip("@#").split("_")[0]
    lossy = 1 if variant >= max_case_variants(letters) else 0
    ph = render_case(entry.placeholder, variant)
    if o.style == "bracket":
        return f"[{ph}]", lossy
    if o.style == "dquote":
        return f'"{ph}"', lossy
    return ph, lossy
