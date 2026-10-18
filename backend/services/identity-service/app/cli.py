"""Operational commands: ``uv run python -m app.cli seed-admin``."""

import argparse
import asyncio
import sys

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


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m app.cli")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("seed-admin", help="provision the seed HL_Admin account (idempotent)")
    args = parser.parse_args(argv)
    if args.command == "seed-admin":
        return asyncio.run(_seed_admin())
    return 1  # pragma: no cover - argparse rejects unknown commands


if __name__ == "__main__":
    sys.exit(main())
