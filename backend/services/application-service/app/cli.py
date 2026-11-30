"""Operational commands: ``uv run python -m app.cli demo-purge | sweep-run``."""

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


def _split(value: str | None) -> set[str]:
    return {part.strip() for part in (value or "").split(",") if part.strip()}


def _add_demo_purge(commands: Any) -> None:
    purge = commands.add_parser(
        "demo-purge",
        help="delete the local demo dataset rows this service owns (APP_ENV=dev only)",
    )
    for flag in ("--account-ids", "--record-ids", "--job-ids", "--cv-version-ids"):
        purge.add_argument(flag, default="", help="comma-separated ids")


async def _sweep_run() -> int:
    """Run the stale and nudge sweep once (infra-baseline 2.11).

    EventBridge Scheduler starts this every hour while SWEEP_TRIGGER is ``scheduled``.
    It calls the same ``SweepService.run_once`` the local loop calls, wired exactly as
    the service wires it, inside an advisory lock: a run that overlaps another does
    nothing and exits 3. The sweep puts nudge emails and placements on the queue for
    the Worker, so it refuses a queue consumed only inside the service (exit 2).
    """
    from app.main import close_clients, create_app
    from app.services.run_lock import SWEEP_LOCK_KEY, run_locked

    state = create_app().state
    try:
        if getattr(state.queue, "consumes_in_process", True):
            print(
                "sweep-run refused: QUEUE_KIND=local is consumed inside the service; "
                "work queued by this command would be lost. It runs with QUEUE_KIND=sqs",
                file=sys.stderr,
            )
            return 2
        result = await run_locked(get_sessionmaker(), SWEEP_LOCK_KEY, state.sweep_service.run_once)
    finally:
        await close_clients(state)
        await get_engine().dispose()
    if result is None:
        print("sweep-run: another run holds the lock; nothing done", file=sys.stderr)
        return 3
    print(
        f"sweep-run: staled={result.staled} flagged={result.flagged} "
        f"nudge_emails={result.emails_enqueued} placements={result.placements_enqueued}"
    )
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m app.cli")
    commands = parser.add_subparsers(dest="command", required=True)
    _add_demo_purge(commands)
    commands.add_parser("sweep-run", help="run the stale and nudge sweep once, under the run lock")
    args = parser.parse_args(argv)
    if args.command == "demo-purge":
        return asyncio.run(_demo_purge(args))
    if args.command == "sweep-run":
        return asyncio.run(_sweep_run())
    return 1  # pragma: no cover - argparse rejects unknown commands


if __name__ == "__main__":
    sys.exit(main())
