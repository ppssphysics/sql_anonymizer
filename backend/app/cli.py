"""Command-line tools for the API container:  python -m app.cli <command>

  openapi [--out FILE]   write the OpenAPI schema (used to generate the frontend's types)
  wait-db [--timeout S]  wait until DATABASE_URL accepts connections (container start-up)
  create-user NAME [--admin] [--password-stdin]
                         create an account with a temporary password (printed once), which
                         must be changed at first login
  set-password NAME [--password-stdin]
                         reset a password to a new temporary one (must be changed at next login)
  disable-user NAME      block an account (takes effect on its next request)
  enable-user NAME       re-enable an account and clear any lockout
  purge-expired          delete the stored content of expired jobs (also runs hourly in the API)
  semantic-check         show whether semantic naming is available and test the AI service

User commands read DATABASE_URL from the environment, e.g. inside the api container:
  docker compose exec api python -m app.cli create-user alice --admin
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


def _session():  # type: ignore[no-untyped-def]
    import os

    from sqlalchemy.orm import sessionmaker

    from .db import make_engine

    url = os.environ.get("DATABASE_URL", "").strip()
    if not url:
        raise SystemExit("error: DATABASE_URL is not set.")
    return sessionmaker(make_engine(url))()


def _read_password(args: argparse.Namespace) -> tuple[str, bool]:
    """(password, generated). From stdin when --password-stdin, else a random temporary one."""
    from .auth import PasswordPolicyError, check_password_policy, generate_temporary_password

    if args.password_stdin:
        password = sys.stdin.readline().rstrip("\r\n")
        try:
            check_password_policy(password)
        except PasswordPolicyError as exc:
            raise SystemExit(f"error: {exc}") from None
        return password, False
    return generate_temporary_password(), True


def _announce(username: str, password: str, generated: bool) -> None:
    if generated:
        print(f"Temporary password for {username}: {password}")
        print("Give it to the user over a secure channel; it must be changed at first login.")


def _cmd_create_user(args: argparse.Namespace) -> int:
    from .audit import AuditLog
    from .auth import hash_password, validate_username
    from .repositories import UserRepository

    try:
        username = validate_username(args.username)
    except ValueError as exc:
        raise SystemExit(f"error: {exc}") from None
    password, generated = _read_password(args)
    with _session() as db:
        repo = UserRepository(db)
        if repo.get_by_username(username) is not None:
            raise SystemExit(f"error: user {username} already exists.")
        user = repo.create(username, hash_password(password), role="admin" if args.admin else "user",
                           must_change_password=True)
        AuditLog(db).record("user_created", user_id=user.id, role=user.role, by="cli")
        db.commit()
    print(f"Created {'admin' if args.admin else 'user'} {username}.")
    _announce(username, password, generated)
    return 0


def _find(db, name: str):  # type: ignore[no-untyped-def]
    from .auth import normalize_username
    from .repositories import UserRepository

    user = UserRepository(db).get_by_username(normalize_username(name))
    if user is None:
        raise SystemExit(f"error: no user named {normalize_username(name)}.")
    return user


def _cmd_set_password(args: argparse.Namespace) -> int:
    from .audit import AuditLog
    from .auth import hash_password

    password, generated = _read_password(args)
    with _session() as db:
        user = _find(db, args.username)
        user.password_hash = hash_password(password)
        user.must_change_password = True
        user.failed_logins = 0
        user.locked_until = None
        AuditLog(db).record("password_reset", user_id=user.id, by="cli")
        db.commit()
        name = user.username
    print(f"Password reset for {name}.")
    _announce(name, password, generated)
    return 0


def _cmd_set_active(args: argparse.Namespace, active: bool) -> int:
    from .audit import AuditLog

    with _session() as db:
        user = _find(db, args.username)
        user.is_active = active
        if active:
            user.failed_logins = 0
            user.locked_until = None
        AuditLog(db).record("user_enabled" if active else "user_disabled", user_id=user.id, by="cli")
        db.commit()
        name = user.username
    print(f"{'Enabled' if active else 'Disabled'} {name}.")
    return 0


def _cmd_purge(_args: argparse.Namespace) -> int:
    from sqlalchemy.orm import sessionmaker

    from .purge import purge_expired

    db = _session()
    factory = sessionmaker(db.get_bind())
    db.close()
    ids = purge_expired(factory)
    print(f"Purged the content of {len(ids)} expired job(s).")
    return 0


def _cmd_semantic_check(_args: argparse.Namespace) -> int:
    from .config import Config, ConfigError
    from .semantic import SemanticNamingError, availability, namer_from_config

    try:
        cfg = Config.from_env()
    except ConfigError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    state = availability(cfg)
    print(f"Semantic naming: {'available' if state.available else 'not available'} ({state.reason}).")
    if not cfg.SEMANTIC_NAMING_URL:
        print("No SEMANTIC_NAMING_URL configured: nothing to test.")
        return 0
    try:
        ms = namer_from_config(cfg).check()
    except SemanticNamingError as exc:
        print(f"Service check failed: {exc.message} ({exc.code})", file=sys.stderr)
        return 2
    print(f"Service is healthy ({ms:.0f} ms).")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m app.cli")
    sub = parser.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("openapi", help="write the OpenAPI schema as JSON")
    p.add_argument("--out", help="output file (default: stdout)")
    p.set_defaults(func=_cmd_openapi)
    p = sub.add_parser("wait-db", help="wait until the database accepts connections")
    p.add_argument("--timeout", type=float, default=60.0)
    p.set_defaults(func=_cmd_wait_db)
    p = sub.add_parser("create-user", help="create an account with a temporary password")
    p.add_argument("username")
    p.add_argument("--admin", action="store_true", help="give the account the admin role")
    p.add_argument("--password-stdin", action="store_true", help="read the password from stdin")
    p.set_defaults(func=_cmd_create_user)
    p = sub.add_parser("set-password", help="reset a password (must be changed at next login)")
    p.add_argument("username")
    p.add_argument("--password-stdin", action="store_true", help="read the password from stdin")
    p.set_defaults(func=_cmd_set_password)
    p = sub.add_parser("disable-user", help="block an account")
    p.add_argument("username")
    p.set_defaults(func=lambda a: _cmd_set_active(a, False))
    p = sub.add_parser("enable-user", help="re-enable an account and clear any lockout")
    p.add_argument("username")
    p.set_defaults(func=lambda a: _cmd_set_active(a, True))
    p = sub.add_parser("purge-expired", help="delete the stored content of expired jobs")
    p.set_defaults(func=_cmd_purge)
    p = sub.add_parser("semantic-check", help="semantic naming status and AI service health")
    p.set_defaults(func=_cmd_semantic_check)
    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
