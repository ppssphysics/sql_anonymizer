"""Command-line tools for the API container:  python -m app.cli <command>

  openapi [--out FILE]   write the OpenAPI schema (used to generate the frontend's types)
"""

from __future__ import annotations

import argparse
import json
import sys


def _cmd_openapi(args: argparse.Namespace) -> int:
    from .config import Config
    from .main import create_app

    app = create_app(Config(ENV="development", SECRET_KEY="openapi-export"))
    text = json.dumps(app.openapi(), indent=2, sort_keys=True) + "\n"
    if args.out:
        with open(args.out, "w", encoding="utf-8") as f:
            f.write(text)
    else:
        sys.stdout.write(text)
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m app.cli")
    sub = parser.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("openapi", help="write the OpenAPI schema as JSON")
    p.add_argument("--out", help="output file (default: stdout)")
    p.set_defaults(func=_cmd_openapi)
    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
