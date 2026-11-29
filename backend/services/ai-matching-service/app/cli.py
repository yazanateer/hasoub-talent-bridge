"""Operational commands: ``uv run python -m app.cli demo-purge`` and
``uv run python -m app.cli job-alerts-run``."""

import argparse
import asyncio
import logging
import sys
from datetime import UTC, date, datetime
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


async def _job_alerts_run(args: argparse.Namespace) -> int:
    """Run one day's Alert_Run now (job-alerts design "Operator command")."""
    from app.clients.identity import HttpIdentityClient
    from app.services.job_alert_rules import business_date
    from app.wiring import job_alert_run

    settings = get_settings()
    if not settings.job_alerts_enabled:
        print("job-alerts-run refused: JOB_ALERTS_ENABLED is false", file=sys.stderr)
        return 2
    day = args.date or business_date(datetime.now(UTC), settings.business_timezone)
    identity = HttpIdentityClient(
        base_url=settings.identity_service_base_url,
        timeout_seconds=settings.identity_client_timeout_seconds,
        internal_api_key=settings.identity_internal_api_key,
    )
    try:
        service = job_alert_run(settings, get_sessionmaker(), identity)
        outcome = await service.run_now(day, baseline=args.baseline)
    finally:
        await identity.aclose()
        await get_engine().dispose()
    if outcome is None:
        print("job-alerts-run: another run holds the lock; nothing done", file=sys.stderr)
        return 3
    print(
        f"job-alerts-run {day.isoformat()}: discovered={outcome.discovered} "
        f"sent={outcome.sent} skipped={outcome.skipped} failed={outcome.failed}"
    )
    return 0


def _add_job_alerts_run(commands: Any) -> None:
    run = commands.add_parser(
        "job-alerts-run",
        help="run one day's job alerts now, under the run lock (JOB_ALERTS_ENABLED=true only)",
    )
    run.add_argument(
        "--date",
        type=date.fromisoformat,
        default=None,
        help="business date YYYY-MM-DD; today in BUSINESS_DAY_TIMEZONE by default",
    )
    run.add_argument(
        "--baseline",
        action="store_true",
        help="run the one-time baseline first (does nothing once it has run)",
    )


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
    # As in app.main: without a root handler the local email sink's INFO records
    # (the Job_Alert it prints) would be dropped. No-op when already configured.
    logging.basicConfig(level=logging.INFO, format="%(levelname)s:     %(name)s: %(message)s")
    parser = argparse.ArgumentParser(prog="python -m app.cli")
    commands = parser.add_subparsers(dest="command", required=True)
    _add_demo_purge(commands)
    _add_job_alerts_run(commands)
    args = parser.parse_args(argv)
    if args.command == "demo-purge":
        return asyncio.run(_demo_purge(args))
    if args.command == "job-alerts-run":
        return asyncio.run(_job_alerts_run(args))
    return 1  # pragma: no cover - argparse rejects unknown commands


if __name__ == "__main__":
    sys.exit(main())
