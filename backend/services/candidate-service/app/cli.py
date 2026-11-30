"""Operational commands: ``uv run python -m app.cli demo-purge | reminders-run``."""

import argparse
import asyncio
import sys
from typing import Any

from app.core.config import get_settings
from app.db.session import get_engine, get_sessionmaker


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


async def _reminders_run() -> int:
    """Send the due one-on-one Reminders once (infra-baseline 2.9).

    EventBridge Scheduler starts this every few minutes while REMINDER_TRIGGER is
    ``scheduled``. It calls the same ``ReminderDispatcher.dispatch_due`` the local loop
    calls, wired exactly as the service wires it, inside an advisory lock: a run that
    overlaps another does nothing and exits 3.
    """
    from app.main import close_clients, create_app
    from app.services.run_lock import REMINDERS_LOCK_KEY, run_locked

    state = create_app().state
    try:
        sent = await run_locked(
            get_sessionmaker(), REMINDERS_LOCK_KEY, state.reminder_dispatcher.dispatch_due
        )
    finally:
        await close_clients(state)
        await get_engine().dispose()
    if sent is None:
        print("reminders-run: another run holds the lock; nothing done", file=sys.stderr)
        return 3
    print(f"reminders-run: sent={sent}")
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
    _add_demo_purge(commands)
    commands.add_parser(
        "reminders-run", help="send the due one-on-one reminders once, under the run lock"
    )
    args = parser.parse_args(argv)
    if args.command == "demo-purge":
        return asyncio.run(_demo_purge(args))
    if args.command == "reminders-run":
        return asyncio.run(_reminders_run())
    return 1  # pragma: no cover - argparse rejects unknown commands


if __name__ == "__main__":
    sys.exit(main())
