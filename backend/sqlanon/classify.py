"""Context-based classification of tokens.

For every identifier-like token this decides:
  * keep it (keyword, built-in, type, hint, allowlisted or system name), or
  * anonymize it, and which *kind* it is (only used to pick the placeholder prefix).

This is a single left-to-right pass over significant tokens with a small amount
of state (parenthesis stack, "pending" object context, alias expectation).
It deliberately is not a full parser so that procedural T-SQL works.
Reversibility never depends on the result: a wrong kind only changes a prefix.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from . import keywords as kw
from .lexer import IDENT_TYPES, Token, TokenType, ident_name, significant, string_parts

# kinds whose dotted prefix parts are schema / database / linked server
OBJECT_KINDS = frozenset(
    {"table", "object", "view", "proc", "function", "trigger", "synonym", "type",
     "sequence", "table_variable"}
)

_COLLATION_RE = re.compile(r"(?i)^(?:[a-z0-9_]+_(?:ci|cs|bin2?)(?:_[a-z0-9]+)*|database_default|catalog_default)$")
_HEAD_WORDS = frozenset({"CREATE", "ALTER", "DROP", "TRUNCATE"})
_HEAD_FILLER = frozenset(
    {"OR", "ALTER", "UNIQUE", "CLUSTERED", "NONCLUSTERED", "COLUMNSTORE", "XML",
     "SPATIAL", "FULLTEXT", "PRIMARY"}
)
_HEAD_OBJECTS = {
    "VIEW": "view", "PROC": "proc", "PROCEDURE": "proc", "FUNCTION": "function",
    "TRIGGER": "trigger", "INDEX": "index", "SCHEMA": "schema", "SYNONYM": "synonym",
    "TYPE": "type", "SEQUENCE": "sequence", "DATABASE": "database",
}
_CLAUSE_WORDS = frozenset(
    {"WHERE", "GROUP", "ORDER", "HAVING", "UNION", "EXCEPT", "INTERSECT", "OPTION",
     "SET", "SELECT", "ON", "WHEN", "VALUES", "OUTPUT", "FOR"}
)
_DML_WORDS = frozenset({"SELECT", "INSERT", "UPDATE", "DELETE", "MERGE"})


@dataclass(slots=True)
class Decision:
    keep: bool
    kind: str | None = None  # for anonymized identifiers
    reason: str | None = None  # for kept tokens


@dataclass(slots=True)
class _Paren:
    label: str  # func, option, with_opts, coldefs, collist, type, table_expr, plain
    func: str | None = None
    alias_after: bool = False


@dataclass(slots=True)
class ClassifyResult:
    decisions: dict[int, Decision] = field(default_factory=dict)
    keep_strings: set[int] = field(default_factory=set)  # USE HINT('...') names
    type_numbers: set[int] = field(default_factory=set)  # numbers in NVARCHAR(50) etc.


class _Classifier:
    def __init__(self, tokens: list[Token], allowlist: frozenset[str]) -> None:
        self.toks = tokens
        self.sig = significant(tokens)
        self.allow = allowlist
        self.res = ClassifyResult()
        self.stack: list[_Paren] = []
        self.match = self._match_parens()
        # state
        self.pending: tuple[str, bool] | None = None  # (kind, alias_ok)
        self.expect_alias = False
        self.from_depth: int | None = None
        self.cte_depth: int | None = None
        self.for_xml_depth: int | None = None
        self.fetch_active = False
        self.head_kind: str | None = None
        self.create_table = False
        self.last_closed: _Paren | None = None
        self.group_end_ctx: tuple[int, str | None, bool] | None = None  # (p, ctx, is_call)

    # ------------------------------------------------------------------ utils
    def tok(self, p: int) -> Token | None:
        return self.toks[self.sig[p]] if 0 <= p < len(self.sig) else None

    def up(self, p: int) -> str | None:
        t = self.tok(p)
        return t.text.upper() if t is not None and t.type == TokenType.WORD else None

    def is_punct(self, p: int, ch: str) -> bool:
        t = self.tok(p)
        return t is not None and t.type in (TokenType.PUNCT, TokenType.OPERATOR) and t.text == ch

    def _match_parens(self) -> dict[int, int]:
        out: dict[int, int] = {}
        st: list[int] = []
        for p, i in enumerate(self.sig):
            t = self.toks[i]
            if t.type == TokenType.PUNCT and t.text == "(":
                st.append(p)
            elif t.type == TokenType.PUNCT and t.text == ")" and st:
                out[st.pop()] = p
        return out

    def in_paren(self, *labels: str) -> bool:
        return any(pr.label in labels for pr in self.stack)

    @property
    def top(self) -> _Paren | None:
        return self.stack[-1] if self.stack else None

    def decide(self, p: int, d: Decision) -> None:
        self.res.decisions[self.sig[p]] = d

    # ---------------------------------------------------------- keep rules
    def keep_reason(self, p: int) -> str | None:
        t = self.tok(p)
        assert t is not None and t.type == TokenType.WORD
        u = t.text.upper()
        nxt = self.tok(p + 1)
        prev_dot = self.is_punct(p - 1, ".")
        next_dot = self.is_punct(p + 1, ".")
        next_paren = self.is_punct(p + 1, "(")
        if prev_dot:
            if u in kw.XML_METHODS and next_paren:
                return "builtin"
            return None
        if next_dot:
            return "keyword" if u in ("INSERTED", "DELETED") else None
        if u.startswith("$"):
            return "keyword" if u in kw.PSEUDO_COLUMNS else None
        if u in kw.RESERVED or u in kw.ODBC_SAFE or u in kw.CONTEXT_KEYWORDS:
            return "keyword"
        if u in kw.DATA_TYPES:
            return "type"
        if u in kw.TABLE_HINTS or u in kw.QUERY_HINTS:
            return "hint"
        if next_paren and u in kw.BUILTIN_FUNCTIONS:
            return "builtin"
        top = self.top
        if (
            top is not None and top.label == "func" and top.func in kw.DATEPART_FUNCTIONS
            and self.is_punct(p - 1, "(") and u in kw.DATEPART_NAMES
        ):
            return "datepart"
        if u in kw.AMBIGUOUS_TYPES and self._type_context(p):
            return "type"
        if u == "MAX" and top is not None and top.label == "type" and self.is_punct(p - 1, "("):
            return "type"
        if u in kw.CONTEXT_HINTS and self.in_paren("option", "with_opts"):
            return "hint"
        if u in kw.FOR_XML_WORDS and self.for_xml_depth is not None:
            return "keyword"
        prev_u = self.up(p - 1)
        if u in kw.CURSOR_OPTIONS and (prev_u == "CURSOR" or prev_u in kw.CURSOR_OPTIONS):
            return "keyword"
        for seq in kw.PRECEDED_BY.get(u, ()):
            if all(self.up(p - len(seq) + k) == w for k, w in enumerate(seq)):
                return "keyword"
        nxt_u = self.up(p + 1)
        if u in kw.FOLLOWED_BY and nxt_u in kw.FOLLOWED_BY[u]:
            return "keyword"
        prev = self.tok(p - 1)
        if u in kw.AFTER_COUNT_WORDS and prev is not None and (
            prev.type in (TokenType.NUMBER, TokenType.VARIABLE) or prev.text == ")"
        ):
            return "keyword"
        if u in kw.BEFORE_COUNT_WORDS and nxt is not None and (
            nxt.type in (TokenType.NUMBER, TokenType.VARIABLE) or nxt.text == "("
        ):
            return "keyword"
        if u == "VALUE" and prev_u == "NEXT" and nxt_u == "FOR":
            return "keyword"
        if u in ("INSERTED", "DELETED") and prev_u in ("FROM", "JOIN"):
            return "keyword"
        if prev_u == "COLLATE" and _COLLATION_RE.match(t.text):
            return "keyword"
        return None

    def _type_context(self, p: int) -> bool:
        prev = self.tok(p - 1)
        if prev is None:
            return False
        prev_u = self.up(p - 1)
        top = self.top
        if prev.type == TokenType.VARIABLE or prev_u == "RETURNS":
            return True
        if self.is_punct(p + 1, "("):
            return True
        if prev_u == "AS":
            p2 = self.tok(p - 2)
            if p2 is not None and p2.type == TokenType.VARIABLE:
                return True
            if top is not None and top.func in ("CAST", "TRY_CAST", "PARSE", "TRY_PARSE"):
                return True
        if self.is_punct(p - 1, "(") and top is not None and top.func in ("CONVERT", "TRY_CONVERT"):
            return True
        if prev.type in IDENT_TYPES:
            if top is not None and top.label == "coldefs" and (
                self.is_punct(p - 2, "(") or self.is_punct(p - 2, ",")
            ):
                return True
            if self.up(p - 2) in ("ADD", "COLUMN"):
                return True
        return False

    def _head(self, p: int) -> str | None:
        """If the words before p are CREATE/ALTER/DROP/TRUNCATE [modifiers], return it."""
        k = p - 1
        while k >= 0 and k >= p - 5:
            u = self.up(k)
            if u in _HEAD_WORDS and not (u == "ALTER" and self.up(k - 1) == "OR"):
                return u
            if u not in _HEAD_FILLER:
                return None
            k -= 1
        return None

    # ------------------------------------------------------------- main loop
    def run(self) -> ClassifyResult:
        p = 0
        n = len(self.sig)
        while p < n:
            t = self.tok(p)
            assert t is not None
            if t.type == TokenType.PUNCT:
                self._punct(p, t)
                p += 1
                continue
            if t.type in (TokenType.BATCH_SEP,):
                self._reset_statement()
                self.stack.clear()
                p += 1
                continue
            if t.type == TokenType.STRING:
                if self.in_paren("option"):
                    _, body = string_parts(t)
                    if body.upper() in kw.USE_HINT_NAMES:
                        self.res.keep_strings.add(self.sig[p])
                self._clear_transient()
                p += 1
                continue
            if t.type == TokenType.NUMBER:
                if self.top is not None and self.top.label == "type":
                    self.res.type_numbers.add(self.sig[p])
                self._clear_transient()
                p += 1
                continue
            if t.type == TokenType.WORD:
                reason = self.keep_reason(p)
                if reason is not None and not self.is_punct(p + 1, "."):
                    self.decide(p, Decision(True, reason=reason))
                    self._keyword(p, t.text.upper())
                    p += 1
                    continue
                if reason is not None and t.text.upper() in ("INSERTED", "DELETED"):
                    # inserted.col / deleted.col
                    self.decide(p, Decision(True, reason=reason))
                    nt = self.tok(p + 2)
                    if nt is not None and nt.type in IDENT_TYPES:
                        p = self._group(p + 2, forced_base="column")
                    else:
                        p += 1
                    continue
            if t.type in IDENT_TYPES or t.type in (TokenType.TEMP_TABLE, TokenType.VARIABLE):
                if t.type == TokenType.VARIABLE and not self.is_punct(p + 1, "."):
                    kind = "variable"
                    if self.pending is not None and self.pending[0] in OBJECT_KINDS:
                        kind = "table_variable"
                    if self.up(p + 1) == "TABLE":
                        kind = "table_variable"
                    self.decide(p, Decision(False, kind=kind))
                    if self.pending is not None and self.pending[0] == "proc" and self.is_punct(p + 1, "="):
                        p += 2  # EXEC @rc = proc
                        continue
                    alias_ok = self.pending is not None and self.pending[1]
                    self._clear_transient()
                    self.expect_alias = alias_ok
                    p += 1
                    continue
                p = self._group(p)
                continue
            # operators, sysvars, sqlcmd, etc.
            self._clear_transient()
            p += 1
        return self.res

    # ---------------------------------------------------------------- pieces
    def _clear_transient(self) -> None:
        self.pending = None
        self.expect_alias = False

    def _reset_statement(self) -> None:
        self._clear_transient()
        self.from_depth = None
        self.cte_depth = None
        self.for_xml_depth = None
        self.fetch_active = False
        self.head_kind = None
        self.create_table = False

    def _punct(self, p: int, t: Token) -> None:
        depth = len(self.stack)
        if t.text == "(":
            self.stack.append(self._paren_label(p))
            self._clear_transient()
        elif t.text == ")":
            closed = self.stack.pop() if self.stack else None
            self.last_closed = closed
            if self.for_xml_depth is not None and len(self.stack) < self.for_xml_depth:
                self.for_xml_depth = None
            if self.from_depth is not None and len(self.stack) < self.from_depth:
                self.from_depth = None
            self._clear_transient()
            if closed is not None and closed.alias_after:
                self.expect_alias = True
            return
        elif t.text == ";":
            self._reset_statement()
        elif t.text == ",":
            self._clear_transient()
            if self.from_depth is not None and self.from_depth == depth:
                self.pending = ("object", True)
        else:  # "."
            self._clear_transient()
        self.group_end_ctx = None

    def _paren_label(self, p: int) -> _Paren:
        prev = self.tok(p - 1)
        prev_u = self.up(p - 1)
        gec = self.group_end_ctx
        if gec is not None and gec[0] == p - 1:
            _, ctx, is_call = gec
            if is_call:
                return _Paren(
                    "table_expr" if self.pending_alias_ctx else "call",
                    alias_after=self.pending_alias_ctx,
                )
            if ctx == "table":
                return _Paren("coldefs" if self.create_table else "collist")
            return _Paren("plain")
        if prev is not None and prev.type == TokenType.WORD:
            d = self.res.decisions.get(self.sig[p - 1])
            if d is not None and d.keep:
                if prev_u in kw.BUILTIN_FUNCTIONS and d.reason in ("builtin", "keyword"):
                    alias_after = self._table_ctx_word(self.up(p - 2))
                    return _Paren("func", func=prev_u, alias_after=alias_after)
                if d.reason == "type":
                    return _Paren("type")
                if prev_u == "OPTION":
                    return _Paren("option")
                if prev_u == "WITH":
                    lc = self.last_closed
                    if self.is_punct(p - 2, ")") and lc is not None and lc.func in ("OPENJSON", "OPENXML", "OPENROWSET"):
                        return _Paren("coldefs", alias_after=True)
                    return _Paren("with_opts")
                if prev_u == "TABLE":
                    return _Paren("coldefs")
                if prev_u in ("FROM", "JOIN", "APPLY", "USING"):
                    return _Paren("table_expr", alias_after=True)
                if prev_u in ("PIVOT", "UNPIVOT"):
                    return _Paren("plain", alias_after=True)
        return _Paren("plain")

    pending_alias_ctx = False

    @staticmethod
    def _table_ctx_word(u: str | None) -> bool:
        return u in ("FROM", "JOIN", "APPLY", "USING")

    def _keyword(self, p: int, u: str) -> None:
        depth = len(self.stack)
        nxt_u = self.up(p + 1)
        prev_u = self.up(p - 1)
        # pass-through words keep a pending object context (DROP TABLE IF EXISTS x)
        if u in ("IF", "EXISTS") and self.pending is not None:
            return
        if u == "AS" and self.expect_alias:
            return
        self._clear_transient()
        if self.for_xml_depth == depth and u not in kw.FOR_XML_WORDS:
            self.for_xml_depth = None
        if u in _DML_WORDS:
            self.fetch_active = False
            self.create_table = False
        if self.from_depth == depth and u in _CLAUSE_WORDS:
            self.from_depth = None
        if self.cte_depth == depth and u in _DML_WORDS:
            self.cte_depth = None
        if u in ("FROM",):
            if self.fetch_active:
                self.pending = ("cursor", False)
            else:
                self.pending = ("table" if prev_u == "DELETE" else "object", True)
                self.from_depth = depth
        elif u in ("JOIN", "APPLY", "USING"):
            self.pending = ("object", True)
        elif u == "INTO":
            if self.fetch_active:
                self.fetch_active = False
            else:
                self.pending = ("table", prev_u == "MERGE")
        elif u == "UPDATE":
            if nxt_u != "STATISTICS" and not self.is_punct(p + 1, "("):
                self.pending = ("table", False)
        elif u == "STATISTICS":
            if prev_u == "UPDATE":
                self.pending = ("table", False)
            elif prev_u in ("CREATE", "DROP"):
                self.pending = ("statistics", False)
                self.head_kind = "statistics"
        elif u == "INSERT":
            if nxt_u != "INTO":
                self.pending = ("table", False)
        elif u == "DELETE":
            if nxt_u != "FROM":
                self.pending = ("table", False)
        elif u == "MERGE":
            if nxt_u not in ("INTO", "JOIN"):
                self.pending = ("table", True)
        elif u == "TABLE":
            head = self._head(p)
            if head is not None:
                self.pending = ("table", False)
                self.create_table = head == "CREATE"
        elif u in _HEAD_OBJECTS and self._head(p) is not None:
            kind = _HEAD_OBJECTS[u]
            self.pending = (kind, False)
            self.head_kind = kind
        elif u == "ON":
            if self.head_kind in ("index", "trigger", "statistics"):
                self.pending = ("table", False)
                self.head_kind = None
        elif u == "REFERENCES":
            self.pending = ("table", False)
        elif u == "CONSTRAINT":
            self.pending = ("constraint", False)
        elif u == "USE":
            self.pending = ("database", False)
        elif u == "GOTO":
            self.pending = ("label", False)
        elif u in ("OPEN", "CLOSE", "DEALLOCATE"):
            self.pending = ("cursor", False)
        elif u == "DECLARE":
            self.pending = ("cursor", False)
        elif u == "FETCH":
            self.fetch_active = True
        elif u in ("EXEC", "EXECUTE"):
            if nxt_u != "AS" and not self.is_punct(p + 1, "("):
                self.pending = ("proc", False)
        elif u == "FOR":
            if self.head_kind == "synonym":
                self.pending = ("object", False)
            if nxt_u in ("XML", "JSON"):
                self.for_xml_depth = depth

    def _is_cte(self, p: int) -> bool:
        prev_u = self.up(p - 1)
        depth = len(self.stack)
        starts = prev_u == "WITH" or (self.is_punct(p - 1, ",") and self.cte_depth == depth)
        if not starts:
            return False
        if self.up(p + 1) == "AS" and self.is_punct(p + 2, "("):
            return True
        if self.is_punct(p + 1, "(") and (p + 1) in self.match:
            close = self.match[p + 1]
            return self.up(close + 1) == "AS" and self.is_punct(close + 2, "(")
        return False

    def _group(self, p: int, forced_base: str | None = None) -> int:
        """Classify a multi-part name starting at p. Returns the next position."""
        parts: list[int] = [p]
        q = p
        while self.is_punct(q + 1, "."):
            q += 1
            while self.is_punct(q + 1, "."):  # db..table (empty schema)
                q += 1
            nt = self.tok(q + 1)
            if nt is not None and (nt.type in IDENT_TYPES or nt.type == TokenType.TEMP_TABLE):
                q += 1
                parts.append(q)
            else:
                break
        end = parts[-1]
        ctx, alias_ok = self.pending if self.pending is not None else (None, False)
        if forced_base is not None:
            ctx, alias_ok = None, False
        is_call = self.is_punct(end + 1, "(") and ctx in (None, "object")
        first = self.tok(parts[0])
        assert first is not None

        if forced_base is not None:
            base = forced_base
        elif self.expect_alias and len(parts) == 1 and first.type in IDENT_TYPES:
            base = "alias"
            alias_ok = False
        elif ctx is not None and len(parts) >= 1:
            base = "function" if (is_call and ctx == "object") else ctx
        elif len(parts) == 1 and self._is_cte(p):
            base = "cte"
            self.cte_depth = len(self.stack)
        elif len(parts) == 1 and self.is_punct(p + 1, ":") and first.type == TokenType.WORD:
            base = "label"
        elif is_call:
            base = "function"
        else:
            base = "column"

        if base in OBJECT_KINDS or base not in ("column",):
            left_kinds = ["schema", "database", "linked_server"]
        elif len(parts) == 2:
            left_kinds = ["qualifier"]
        else:
            left_kinds = ["object", "schema", "database"]

        names = [ident_name(self.tok(k)) for k in parts]  # type: ignore[arg-type]
        lowered = [nm.lower() for nm in names]
        system = len(parts) >= 2 and lowered[-2] in kw.SYSTEM_SCHEMAS
        for idx, k in enumerate(reversed(parts)):
            tk = self.tok(k)
            assert tk is not None
            name_l = lowered[len(parts) - 1 - idx]
            if tk.type == TokenType.TEMP_TABLE:
                kind = "global_temp_table" if tk.text.startswith("##") else "temp_table"
                self.decide(k, Decision(False, kind=kind))
                continue
            if tk.type == TokenType.VARIABLE:
                self.decide(k, Decision(False, kind="variable"))
                continue
            if name_l in self.allow:
                self.decide(k, Decision(True, reason="allowlist"))
                continue
            if system and idx <= 1:
                self.decide(k, Decision(True, reason="system"))
                continue
            if idx == 0 and name_l in kw.SYSTEM_PROCEDURES:
                self.decide(k, Decision(True, reason="system"))
                continue
            if idx == 0 and tk.type == TokenType.WORD and self.is_punct(k - 1, ".") \
                    and tk.text.upper() in kw.XML_METHODS and self.is_punct(k + 1, "("):
                self.decide(k, Decision(True, reason="builtin"))
                continue
            kind = base if idx == 0 else left_kinds[min(idx - 1, len(left_kinds) - 1)]
            if base != "column" and idx == 3:
                kind = "linked_server"
            self.decide(k, Decision(False, kind=kind))

        self._clear_transient()
        self.group_end_ctx = (end, ctx, is_call)
        self.pending_alias_ctx = alias_ok
        if alias_ok and not is_call:
            self.expect_alias = True
        return end + 1


def classify(tokens: list[Token], allowlist: frozenset[str] | None = None) -> ClassifyResult:
    """Classify the identifier-like tokens of an already comment-free token list
    (comments are tolerated and ignored)."""
    allow = frozenset(a.lower() for a in (allowlist if allowlist is not None else kw.DEFAULT_ALLOWLIST))
    return _Classifier(tokens, allow).run()
