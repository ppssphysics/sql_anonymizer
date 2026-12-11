"""UPCOMING FEATURE (not active): semantic naming through an internal AI service.

Goal: instead of opaque placeholders (tbl_0001, col_0003), give the external AI neutral but
meaningful names (tbl_party, col_party_key) so it understands how tables relate, which helps
data modelling and optimisation. The internal AI service proposes the names; this module asks
it, then checks every proposal before anything could use it.

What is sent: identifier names and their kinds (table, column, schema, ...), and which columns
are used with which tables. Never SQL text, string values, numbers or variables.
That still means REAL NAMES leave this server, so the service must be an internal, approved
one. It is never the external AI the user pastes into.

Status: the client, the request/response contract and the validation are implemented and tested
with a fake service. Applying the names to the output is not: it needs a new mapping format
(mapping v2, placeholders with aliases). Until then IMPLEMENTED is False and the feature
reports itself unavailable whatever the configuration. See docs/semantic-naming-service.md.
"""

from __future__ import annotations

import json
import re
import time
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from typing import Protocol
from urllib.parse import urljoin, urlparse

from sqlanon import Mapping
from sqlanon import keywords as kw

from .config import Config

IMPLEMENTED = False  # flip only once aliases can be applied and restored (mapping v2)
CONTRACT_VERSION = 1
MAX_RESPONSE_BYTES = 2 * 1024 * 1024
ALIAS_RE = re.compile(r"^[a-z][a-z0-9_]{1,39}$")
# Our own placeholder namespace (tbl_0001, col_12, ...): an alias may never look like one.
_PLACEHOLDER_LIKE = re.compile(r"^[a-z]{1,4}_\d+$")
# Kinds that are sent. Strings, numbers and variables never are.
SENT_CATEGORIES = ("identifier",)
SKIPPED_PREFIXES = ("@", "#")


class SemanticNamingError(RuntimeError):
    """The service is unavailable or answered badly. ``code`` is safe to log and show."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


@dataclass(frozen=True)
class Entity:
    ref: str  # opaque reference: the placeholder (e.g. "tbl_0001"), never sent back as a name
    kind: str  # table, view, column, schema, ...
    name: str  # the REAL name (sent to the internal service only)


@dataclass(frozen=True)
class Usage:
    """A column seen together with a table-like object (qualifier or FROM context)."""

    column_ref: str
    object_ref: str


@dataclass
class NamingRequest:
    entities: list[Entity]
    usages: list[Usage] = field(default_factory=list)
    dialect: str = "tsql"

    def to_json(self) -> dict:
        return {
            "contract_version": CONTRACT_VERSION,
            "dialect": self.dialect,
            "task": "Propose a short, neutral, descriptive name for each entity. Keep the "
                    "relationships recognisable. Never repeat the original name or a part of it.",
            "entities": [{"ref": e.ref, "kind": e.kind, "name": e.name} for e in self.entities],
            "usages": [{"column": u.column_ref, "object": u.object_ref} for u in self.usages],
        }


class SemanticNamer(Protocol):
    def suggest(self, request: NamingRequest) -> dict[str, str]: ...
    def check(self) -> float: ...


# ------------------------------------------------------------------ request building
def build_request(mapping: Mapping) -> NamingRequest:
    """Identifier entries only. Variables and temp tables are skipped (local, low value)."""
    entities = [
        Entity(ref=e.placeholder, kind=(e.kinds[0] if e.kinds else "object"), name=e.original)
        for e in mapping.entries
        if e.category in SENT_CATEGORIES and not e.original.startswith(SKIPPED_PREFIXES)
    ]
    return NamingRequest(entities=entities)


# ------------------------------------------------------------------ validation
@dataclass
class ValidationResult:
    accepted: dict[str, str]
    rejected: dict[str, str]  # ref -> reason code (never the proposed text: it may echo a name)


def validate_aliases(request: NamingRequest, proposed: dict[str, str]) -> ValidationResult:
    """Fail closed: a proposal is used only if it is neutral, unique and contains no original."""
    by_ref = {e.ref: e for e in request.entities}
    originals = [e.name for e in request.entities]  # raw: camelCase boundaries matter in _leaks
    accepted: dict[str, str] = {}
    rejected: dict[str, str] = {}
    seen: set[str] = set()
    for ref, alias in proposed.items():
        if ref not in by_ref:
            continue  # unknown refs are ignored
        a = alias.strip().casefold() if isinstance(alias, str) else ""
        if not ALIAS_RE.match(a):
            rejected[ref] = "bad_format"
        elif _PLACEHOLDER_LIKE.match(a):
            rejected[ref] = "placeholder_like"
        elif a.upper() in kw.RESERVED or a.upper() in kw.KNOWN_VOCABULARY:
            rejected[ref] = "keyword"
        elif any(_leaks(a, o) for o in originals):
            rejected[ref] = "contains_original"
        elif a in seen:
            rejected[ref] = "duplicate"
        else:
            accepted[ref] = a
            seen.add(a)
    for ref in by_ref:
        if ref not in accepted and ref not in rejected:
            rejected[ref] = "missing"
    return ValidationResult(accepted, rejected)


def _leaks(alias: str, original: str) -> bool:
    compact = re.sub(r"[^a-z0-9]", "", original.casefold())
    alias_compact = alias.replace("_", "")
    if alias_compact == compact or (len(compact) >= 4 and compact in alias_compact):
        return True
    # any 4+ character word of the original (CustomerName -> customer, name) is a leak
    words = [w for w in re.findall(r"[a-z][a-z0-9]*", re.sub(r"(?<=[a-z0-9])(?=[A-Z])", " ", original).casefold()) if len(w) >= 4]
    return any(w in alias_compact for w in words)


# ------------------------------------------------------------------ HTTP client
class HttpSemanticNamer:
    """Talks to the internal service: POST {url}/v1/names, GET {url}/health.

    stdlib only (no new dependency). No redirects are followed: a redirect could send real
    names to another host.
    """

    def __init__(self, url: str, token: str = "", timeout: float = 30.0) -> None:
        self.base = url.rstrip("/") + "/"
        self.host = urlparse(url).hostname
        self.token = token
        self.timeout = timeout
        self._opener = urllib.request.build_opener(_NoRedirect)

    def _call(self, method: str, path: str, body: dict | None = None) -> dict:
        data = None if body is None else json.dumps(body).encode("utf-8")
        req = urllib.request.Request(urljoin(self.base, path), data=data, method=method)
        req.add_header("Accept", "application/json")
        if data is not None:
            req.add_header("Content-Type", "application/json")
        if self.token:
            req.add_header("Authorization", f"Bearer {self.token}")
        try:
            with self._opener.open(req, timeout=self.timeout) as res:
                raw = res.read(MAX_RESPONSE_BYTES + 1)
        except urllib.error.HTTPError as exc:
            raise SemanticNamingError("service_error", f"The naming service answered HTTP {exc.code}.") from None
        except TimeoutError:
            raise SemanticNamingError("timeout", "The naming service did not answer in time.") from None
        except (urllib.error.URLError, OSError):
            raise SemanticNamingError("unreachable", "The naming service cannot be reached.") from None
        if len(raw) > MAX_RESPONSE_BYTES:
            raise SemanticNamingError("bad_response", "The naming service answer is too large.")
        try:
            out = json.loads(raw)
        except ValueError:
            raise SemanticNamingError("bad_response", "The naming service did not answer JSON.") from None
        if not isinstance(out, dict):
            raise SemanticNamingError("bad_response", "The naming service answer has the wrong shape.")
        return out

    def suggest(self, request: NamingRequest) -> dict[str, str]:
        out = self._call("POST", "v1/names", request.to_json())
        names = out.get("names")
        if not isinstance(names, list):
            raise SemanticNamingError("bad_response", "The naming service answer has no names.")
        result: dict[str, str] = {}
        for item in names:
            if isinstance(item, dict) and isinstance(item.get("ref"), str) and isinstance(item.get("alias"), str):
                result[item["ref"]] = item["alias"]
        return result

    def check(self) -> float:
        """Health check. Returns the round-trip time in milliseconds."""
        t0 = time.perf_counter()
        out = self._call("GET", "health")
        if out.get("status") != "ok":
            raise SemanticNamingError("unhealthy", "The naming service reports it is not ready.")
        return (time.perf_counter() - t0) * 1000


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):  # type: ignore[no-untyped-def]
        return None  # an HTTPError is raised instead


# ------------------------------------------------------------------ availability
@dataclass(frozen=True)
class Availability:
    available: bool
    reason: str  # not_implemented | disabled | not_configured | ready


def availability(cfg: Config) -> Availability:
    if not IMPLEMENTED:
        return Availability(False, "not_implemented")
    if not cfg.SEMANTIC_NAMING_ENABLED:
        return Availability(False, "disabled")
    if not cfg.SEMANTIC_NAMING_URL:
        return Availability(False, "not_configured")
    return Availability(True, "ready")


def namer_from_config(cfg: Config) -> HttpSemanticNamer:
    return HttpSemanticNamer(cfg.SEMANTIC_NAMING_URL, cfg.SEMANTIC_NAMING_TOKEN, cfg.SEMANTIC_NAMING_TIMEOUT_SECONDS)
