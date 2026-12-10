"""Mapping between placeholders and original values, plus JSON (de)serialization."""

from __future__ import annotations

import copy
import json
import re
import uuid
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from typing import Any

from . import keywords as kw

FORMAT = "sqlanon-mapping"
VERSION = 1

PREFIXES = ("db", "sch", "tbl", "vw", "proc", "fn", "obj", "col", "a", "cte", "str",
            "tmp", "gtmp", "v", "num")
# A bare token that collides with our placeholder namespace (case-insensitive).
PLACEHOLDER_NAME_RE = re.compile(r"(?i)^(?:" + "|".join(PREFIXES) + r")_\d+$")
# A canonical placeholder as stored in a mapping (with optional sigil).
_STORED_RE = re.compile(r"^(@|##|#)?(" + "|".join(PREFIXES) + r")_(\d{4,})$")
_PARSE_RE = re.compile(r"^(@|##|#)?([A-Za-z]+)_(\d+)$")

PREFIX_BY_KIND = {
    "database": "db",
    "schema": "sch",
    "table": "tbl",
    "view": "vw",
    "proc": "proc",
    "function": "fn",
    "column": "col",
    "alias": "a",
    "cte": "cte",
    "variable": "v",
    "table_variable": "v",
    "temp_table": "tmp",
    "global_temp_table": "gtmp",
    "string": "str",
    "number": "num",
}
# Kinds that do not carry information and are refined by a later, specific kind.
GENERIC_KINDS = frozenset({"object", "qualifier"})

_REGULAR_IDENT_RE = re.compile(r"^[^\W\d][\w@$#]*$")

CATEGORIES = ("identifier", "string", "number")


class MappingError(ValueError):
    """Invalid mapping file or inconsistent mapping usage."""


def prefix_for_kinds(kinds: list[str]) -> str:
    for k in kinds:
        if k not in GENERIC_KINDS:
            return PREFIX_BY_KIND.get(k, "obj")
    return "obj"


def needs_brackets(name: str) -> bool:
    """True if ``name`` must be delimited to be used as an identifier."""
    return not _REGULAR_IDENT_RE.match(name) or name.upper() in kw.RESERVED


def _case_mask(k: int, n_letters: int) -> int:
    full = (1 << n_letters) - 1
    if k == 1:
        return full
    if k == full:
        return 1
    return k


def max_case_variants(prefix: str) -> int:
    return 1 << len(prefix)


def render_case(placeholder: str, variant: int) -> str:
    """Encode a case-variant index in the letter case of the placeholder prefix.

    Variant 0 is all lower case, variant 1 all upper case, others mix cases. This
    lets ``Orders`` and ``ORDERS`` share one placeholder yet round-trip exactly.
    """
    m = _PARSE_RE.match(placeholder)
    if m is None or variant == 0:
        return placeholder
    sigil, prefix, digits = m.group(1) or "", m.group(2), m.group(3)
    if variant >= max_case_variants(prefix):
        return placeholder
    mask = _case_mask(variant, len(prefix))
    letters = "".join(c.upper() if mask >> j & 1 else c for j, c in enumerate(prefix))
    return f"{sigil}{letters}_{digits}"


def parse_case(text: str) -> tuple[str, int] | None:
    """Inverse of :func:`render_case`: (canonical placeholder, variant)."""
    m = _PARSE_RE.match(text)
    if m is None:
        return None
    sigil, letters, digits = m.group(1) or "", m.group(2), m.group(3)
    mask = sum(1 << j for j, c in enumerate(letters) if c.isupper())
    return f"{sigil}{letters.lower()}_{digits}", _case_mask(mask, len(letters))


@dataclass
class MappingEntry:
    placeholder: str  # canonical: tbl_0001, @v_0001, #tmp_0001, ##gtmp_0001, str_0001, num_0001
    original: str  # identifier name (unquoted, with @/# sigil) | raw string body | number text
    original_token: str  # first token as it appeared, e.g. [Order Details] or N'Zürich'
    kinds: list[str]
    category: str = "identifier"
    needs_brackets: bool = False  # restore bare AI tokens as [..] because the name requires it
    always_bracketed: bool = False  # every original occurrence was [..]
    variants: list[str] = field(default_factory=list)  # exact spellings; [0] == original
    n_prefix: bool = False  # strings: every occurrence had N'' and the value is non-ASCII
    occurrences: int = 0

    @property
    def key(self) -> str:
        return entry_key(self.category, self.original, self.placeholder)


def entry_key(category: str, original: str, placeholder: str = "") -> str:
    if category == "string":
        return "s:" + original
    if category == "number":
        return "n:" + original
    if placeholder.startswith("@"):
        return "v:" + original.casefold()
    if placeholder.startswith("#"):
        return "t:" + original.casefold()
    return "i:" + original.casefold()


@dataclass
class Mapping:
    job_id: str = field(default_factory=lambda: str(uuid.uuid4()))
    created_at: str = field(
        default_factory=lambda: datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    )
    dialect: str = "tsql"
    source_sha256: str = ""
    options: dict[str, Any] = field(default_factory=dict)
    newline: str | None = None  # "lf" | "crlf" | None (mixed / unknown)
    source_encoding: str | None = None
    entries: list[MappingEntry] = field(default_factory=list)

    def __post_init__(self) -> None:
        self._reindex()

    # ---------------------------------------------------------- indexing
    def _reindex(self) -> None:
        self._by_key: dict[str, MappingEntry] = {}
        self._by_ph: dict[str, MappingEntry] = {}
        self._counters: dict[str, int] = {}
        for e in self.entries:
            self._index(e)

    def _index(self, e: MappingEntry) -> None:
        if e.key in self._by_key or e.placeholder.lower() in self._by_ph:
            raise MappingError(f"Duplicate mapping entry for placeholder {e.placeholder}")
        self._by_key[e.key] = e
        self._by_ph[e.placeholder.lower()] = e
        m = _STORED_RE.match(e.placeholder)
        if m:
            prefix, num = m.group(2), int(m.group(3))
            self._counters[prefix] = max(self._counters.get(prefix, 0), num)

    def get(self, key: str) -> MappingEntry | None:
        return self._by_key.get(key)

    def by_placeholder(self, placeholder: str) -> MappingEntry | None:
        return self._by_ph.get(placeholder.lower())

    def new_placeholder(self, prefix: str, sigil: str = "") -> str:
        n = self._counters.get(prefix, 0) + 1
        self._counters[prefix] = n
        return f"{sigil}{prefix}_{n:04d}"

    def add(self, e: MappingEntry) -> MappingEntry:
        self.entries.append(e)
        self._index(e)
        return e

    def copy(self) -> "Mapping":
        return copy.deepcopy(self)

    # ---------------------------------------------------------- JSON
    def to_dict(self) -> dict[str, Any]:
        return {
            "format": FORMAT,
            "version": VERSION,
            "job_id": self.job_id,
            "created_at": self.created_at,
            "dialect": self.dialect,
            "source_sha256": self.source_sha256,
            "options": self.options,
            "newline": self.newline,
            "source_encoding": self.source_encoding,
            "entries": [asdict(e) for e in self.entries],
        }

    def to_json(self) -> str:
        return json.dumps(self.to_dict(), ensure_ascii=False, indent=2)

    def filename(self) -> str:
        try:
            ts = datetime.strptime(self.created_at, "%Y-%m-%dT%H:%M:%SZ").strftime("%Y%m%d-%H%M")
        except ValueError:
            ts = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M")
        return f"mapping_{self.job_id[:8]}_{ts}.json"

    @classmethod
    def from_json(cls, text: str | bytes) -> "Mapping":
        try:
            data = json.loads(text)
        except (ValueError, UnicodeDecodeError) as exc:
            raise MappingError("The mapping file is not valid JSON.") from exc
        return cls.from_dict(data)

    @classmethod
    def from_dict(cls, data: Any) -> "Mapping":
        if not isinstance(data, dict):
            raise MappingError("The mapping file must contain a JSON object.")
        if data.get("format") != FORMAT:
            raise MappingError(f'Not a mapping file: "format" must be "{FORMAT}".')
        if data.get("version") != VERSION:
            raise MappingError(
                f"Unsupported mapping version {data.get('version')!r}; this tool reads version {VERSION}."
            )
        _req(data, "job_id", str)
        _req(data, "created_at", str)
        _req(data, "dialect", str)
        _req(data, "source_sha256", str)
        _req(data, "options", dict)
        _req(data, "entries", list)
        if data["dialect"] != "tsql":
            raise MappingError('Unsupported dialect: only "tsql" is supported.')
        newline = data.get("newline")
        if newline not in (None, "lf", "crlf"):
            raise MappingError('"newline" must be "lf", "crlf" or null.')
        enc = data.get("source_encoding")
        if enc is not None and not isinstance(enc, str):
            raise MappingError('"source_encoding" must be a string or null.')
        entries = [_entry_from_dict(i, e) for i, e in enumerate(data["entries"])]
        try:
            return cls(
                job_id=data["job_id"],
                created_at=data["created_at"],
                dialect=data["dialect"],
                source_sha256=data["source_sha256"],
                options=data["options"],
                newline=newline,
                source_encoding=enc,
                entries=entries,
            )
        except MappingError:
            raise


def _req(d: dict[str, Any], key: str, typ: type) -> None:
    if key not in d:
        raise MappingError(f'Missing required field "{key}".')
    if not isinstance(d[key], typ) or (typ is int and isinstance(d[key], bool)):
        raise MappingError(f'Field "{key}" has the wrong type (expected {typ.__name__}).')


_ENTRY_FIELDS: dict[str, type] = {
    "placeholder": str,
    "original": str,
    "original_token": str,
    "kinds": list,
    "category": str,
    "needs_brackets": bool,
    "always_bracketed": bool,
    "variants": list,
    "n_prefix": bool,
    "occurrences": int,
}


def _entry_from_dict(i: int, e: Any) -> MappingEntry:
    where = f"entry #{i + 1}"
    if not isinstance(e, dict):
        raise MappingError(f"{where}: must be an object.")
    unknown = set(e) - set(_ENTRY_FIELDS)
    if unknown:
        raise MappingError(f"{where}: unknown field(s) {sorted(unknown)}.")
    for k, typ in _ENTRY_FIELDS.items():
        try:
            _req(e, k, typ)
        except MappingError as exc:
            raise MappingError(f"{where}: {exc}") from None
    if not _STORED_RE.match(e["placeholder"]):
        raise MappingError(f"{where}: invalid placeholder format.")
    if e["category"] not in CATEGORIES:
        raise MappingError(f"{where}: invalid category.")
    if not all(isinstance(k, str) for k in e["kinds"]) or not all(
        isinstance(v, str) for v in e["variants"]
    ):
        raise MappingError(f"{where}: kinds and variants must be lists of strings.")
    if not e["original"] and e["category"] != "string":
        raise MappingError(f"{where}: empty original value.")
    if e["variants"] and e["variants"][0] != e["original"]:
        raise MappingError(f"{where}: variants[0] must equal original.")
    return MappingEntry(**e)
