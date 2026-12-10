"""Command-line tools for the API container:  python -m app.cli <command>

  openapi [--out FILE]   write the OpenAPI schema (used to generate the frontend's types)
  wait-db [--timeout S]  wait until DATABASE_URL accepts connections (container start-up)
"""

from __future__ import annotations

import argparse
import json
import sys


def _cmd_openapi(args: argparse.Namespace) -> int:
    from .config import Config
    from .main import create_app

    app = create_app(Config(ENV="development", SECRET_KEY="openapi-export",
                            DATABASE_URL="sqlite+pysqlite:///:memory:"))
    text = json.dumps(app.openapi(), indent=2, sort_keys=True) + "\n"
    if args.out:
        with open(args.out, "w", encoding="utf-8") as f:
            f.write(text)
    else:
        sys.stdout.write(text)
    return 0


def _cmd_wait_db(args: argparse.Namespace) -> int:
    import os
    import time

    from sqlalchemy import create_engine, text
    from sqlalchemy.exc import SQLAlchemyError

    url = os.environ.get("DATABASE_URL", "").strip()
    if not url:
        print("wait-db: DATABASE_URL is not set.", file=sys.stderr)
        return 1
    engine = create_engine(url, hide_parameters=True, pool_pre_ping=True)
    deadline = time.monotonic() + args.timeout
    try:
        while True:
            try:
                with engine.connect() as conn:
                    conn.execute(text("SELECT 1"))
                print("wait-db: database is ready.")
                return 0
            except SQLAlchemyError as exc:
                if time.monotonic() > deadline:
                    # class name only: the message can contain the host and user name
                    print(f"wait-db: database not reachable ({type(exc).__name__}).", file=sys.stderr)
                    return 1
                time.sleep(1)
    finally:
        engine.dispose()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m app.cli")
    sub = parser.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("openapi", help="write the OpenAPI schema as JSON")
    p.add_argument("--out", help="output file (default: stdout)")
    p.set_defaults(func=_cmd_openapi)
    p = sub.add_parser("wait-db", help="wait until the database accepts connections")
    p.add_argument("--timeout", type=float, default=60.0)
    p.set_defaults(func=_cmd_wait_db)
    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
