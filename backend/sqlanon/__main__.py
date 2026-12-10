"""CLI:  python -m sqlanon anonymize in.sql --out anon.sql --mapping map.json
       python -m sqlanon deanonymize ai.sql --mapping map.json --out restored.sql
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from . import (
    AdjacentTokenError,
    AnonymizeOptions,
    DecodeError,
    Mapping,
    MappingError,
    PlaceholderCollisionError,
    SqlLexError,
    anonymize,
    deanonymize,
    decode_sql_bytes,
)


def _write(path: str, text: str, encoding: str = "utf-8") -> None:
    with open(path, "w", encoding=encoding, newline="") as f:
        f.write(text)


def _cmd_anonymize(a: argparse.Namespace) -> int:
    decoded = decode_sql_bytes(Path(a.input).read_bytes())
    existing = Mapping.from_json(Path(a.extend).read_bytes()) if a.extend else None
    opts = AnonymizeOptions(anonymize_numbers=a.numbers, anonymize_aliases=not a.keep_aliases)
    if a.allow:
        opts.allowlist = tuple(opts.allowlist) + tuple(x.strip() for x in a.allow.split(","))
    res = anonymize(decoded.text, existing_mapping=existing, options=opts)
    res.mapping.source_encoding = res.mapping.source_encoding or decoded.codec
    print(f"Input encoding: {decoded.encoding}", file=sys.stderr)
    for w in res.warnings:
        print(f"WARNING: {w}", file=sys.stderr)
    _write(a.mapping, res.mapping.to_json())
    print(f"Mapping written to {a.mapping} (CONFIDENTIAL: keep internal, never send to the AI)",
          file=sys.stderr)
    if not res.leak_report.ok:
        print("LEAK CHECK FAILED: anonymized output NOT written. Findings:", file=sys.stderr)
        for f in res.leak_report.findings:
            print(f"  line {f.line}, col {f.col}: original of {f.placeholder} ({f.reason})",
                  file=sys.stderr)
        return 2
    if a.out:
        _write(a.out, res.anonymized_sql)
    else:
        sys.stdout.write(res.anonymized_sql)
    return 0


def _cmd_deanonymize(a: argparse.Namespace) -> int:
    decoded = decode_sql_bytes(Path(a.input).read_bytes())
    mapping = Mapping.from_json(Path(a.mapping).read_bytes())
    res = deanonymize(decoded.text, mapping)
    r = res.report
    for loc in r.near_misses:
        print(f"WARNING near-miss placeholder at line {loc.line}, col {loc.col}: {loc.text}",
              file=sys.stderr)
    for w in r.warnings:
        print(f"WARNING: {w}", file=sys.stderr)
    if r.unknown_identifiers:
        print("New identifiers introduced by the AI: " + ", ".join(r.unknown_identifiers),
              file=sys.stderr)
    if r.unused_placeholders:
        print(f"{len(r.unused_placeholders)} placeholder(s) not used in the AI output.",
              file=sys.stderr)
    if r.ai_comments:
        print(f"{len(r.ai_comments)} comment(s) added by the AI were kept.", file=sys.stderr)
    if a.out:
        _write(a.out, res.restored_sql, a.encoding)
    else:
        sys.stdout.write(res.restored_sql)
    return 0


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="python -m sqlanon")
    sub = p.add_subparsers(dest="cmd", required=True)
    an = sub.add_parser("anonymize", help="strip comments and anonymize a T-SQL script")
    an.add_argument("input")
    an.add_argument("--out", help="anonymized SQL output file (default: stdout)")
    an.add_argument("--mapping", required=True, help="mapping JSON output file")
    an.add_argument("--extend", help="existing mapping JSON to extend (shared placeholders)")
    an.add_argument("--numbers", action="store_true", help="also anonymize numeric literals")
    an.add_argument("--keep-aliases", action="store_true", help="do not anonymize table aliases")
    an.add_argument("--allow", help="extra comma-separated allowlist entries")
    an.set_defaults(func=_cmd_anonymize)
    de = sub.add_parser("deanonymize", help="restore original names in AI output")
    de.add_argument("input")
    de.add_argument("--mapping", required=True)
    de.add_argument("--out", help="restored SQL output file (default: stdout)")
    de.add_argument("--encoding", default="utf-8", help="output encoding (default utf-8)")
    de.set_defaults(func=_cmd_deanonymize)
    a = p.parse_args(argv)
    try:
        return a.func(a)
    except (SqlLexError, PlaceholderCollisionError, AdjacentTokenError, MappingError, DecodeError, OSError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
