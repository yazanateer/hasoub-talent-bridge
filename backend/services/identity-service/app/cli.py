"""Operational commands: ``uv run python -m app.cli seed-admin | demo-purge``."""

import argparse
import asyncio
import sys
from typing import Any

from app.core.config import get_settings
from app.db.session import get_engine, get_sessionmaker
from app.services.auth_provider import build_auth_provider
from app.services.errors import ValidationFailed
from app.services.seed import seed_admin


async def _seed_admin() -> int:
    settings = get_settings()
    provider = build_auth_provider(settings)
    try:
        async with get_sessionmaker()() as db:
            result = await seed_admin(db, provider, settings)
    except ValidationFailed as exc:
        print(f"seed-admin: {exc.message}", file=sys.stderr)
        return 2
    finally:
        await get_engine().dispose()
    if result.created:
        print(f"seed-admin: created HL_Admin {result.account.email}")
    else:
        print(f"seed-admin: account {result.account.email} already exists; nothing to do")
    return 0


async def _demo_purge(args: argparse.Namespace) -> int:
    from app.services.demo_purge import (
        SPEC,
        DemoPurgeRefused,
        check_environment,
        load_metadata,
        purge,
    )

    settings = get_settings()
    try:
        check_environment(settings.app_env)
    except DemoPurgeRefused as exc:
        print(str(exc), file=sys.stderr)
        return 2
    ids = {
        "accounts": _split(args.account_ids),
        "records": _split(args.record_ids),
        "jobs": _split(args.job_ids),
        "cv_versions": _split(args.cv_version_ids),
    }
    try:
        async with get_sessionmaker()() as db, db.begin():
            counts = await purge(db, load_metadata(), SPEC, ids)
    finally:
        await get_engine().dispose()
    total = sum(counts.values())
    detail = ", ".join(f"{table}={count}" for table, count in sorted(counts.items()))
    print(f"demo-purge: removed {total} rows" + (f" ({detail})" if detail else ""))
    return 0


def _split(value: str | None) -> set[str]:
    return {part.strip() for part in (value or "").split(",") if part.strip()}


def _add_demo_purge(commands: Any) -> None:
    purge = commands.add_parser(
        "demo-purge",
        help="delete the local demo dataset rows this service owns (APP_ENV=dev only)",
    )
    for flag in ("--account-ids", "--record-ids", "--job-ids", "--cv-version-ids"):
        purge.add_argument(flag, default="", help="comma-separated ids")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m app.cli")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("seed-admin", help="provision the seed HL_Admin account (idempotent)")
    _add_demo_purge(commands)
    args = parser.parse_args(argv)
    if args.command == "seed-admin":
        return asyncio.run(_seed_admin())
    if args.command == "demo-purge":
        return asyncio.run(_demo_purge(args))
    return 1  # pragma: no cover - argparse rejects unknown commands


if __name__ == "__main__":
    sys.exit(main())
