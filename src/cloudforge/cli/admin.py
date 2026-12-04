"""Admin bootstrap CLI: create the first admin without default credentials."""

from __future__ import annotations

import argparse
import getpass
import os
import sys
from pathlib import Path

from cloudforge.control_plane.db import Database
from cloudforge.control_plane.security import hash_password, validate_password, validate_username


def create_admin(database: Database, username: str, password: str) -> dict:
    normalized = validate_username(username)
    validate_password(password)
    if database.get_user_by_username(normalized) is not None:
        raise ValueError("username already exists")
    return database.create_user(normalized, hash_password(password), "admin")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="CloudForge admin bootstrap")
    sub = parser.add_subparsers(dest="command", required=True)
    create = sub.add_parser("create-admin", help="create an administrator account")
    create.add_argument("--username", required=True)
    create.add_argument(
        "--db-path",
        default=os.getenv("CLOUDFORGE_DB_PATH", "var/cloudforge.db"),
    )
    args = parser.parse_args(argv)
    if args.command != "create-admin":
        return 2
    password = getpass.getpass("Admin password: ")
    confirm = getpass.getpass("Confirm password: ")
    if password != confirm:
        print("Passwords do not match.", file=sys.stderr)
        return 1
    database = Database(Path(args.db_path))
    database.initialize()
    try:
        user = create_admin(database, args.username, password)
    except ValueError as exc:
        print(str(exc), file=sys.stderr)
        return 1
    print(f"Created admin user: {user['username']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
