"""``uv run python -m demo seed|purge`` from backend/demo (ui-integration 12).

Exit codes: 0 done; 1 a step failed (the message names the service, the step
and the fix; earlier records stay and a re-run completes them); 2 refused by
the guard or the preflight before any write.
"""

import argparse
import os
import sys

from demo import guard, preflight
from demo.client import Services, StepFailed
from demo.config import load_config
from demo.dataset import ADMIN_EMAIL
from demo.purge import purge
from demo.seed import Report, ensure_admin, login, seed


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m demo")
    parser.add_argument("command", choices=("seed", "purge"))
    args = parser.parse_args(argv)

    config = load_config()
    refused = guard.check(config.urls, os.environ, password=config.password)
    if refused:
        for failure in refused:
            print(f"refused: {failure.message}", file=sys.stderr)
        return 2

    services = Services(config)
    try:
        unhealthy = preflight.check_health(services)
        if unhealthy:
            for problem in unhealthy:
                print(f"preflight: {problem.message}", file=sys.stderr)
            return 2
        try:
            if args.command == "seed":
                # The admin is needed for the migration probes; seed-admin is idempotent.
                report = Report()
                admin = ensure_admin(services, config, report)
                missing = preflight.check_migrated(services, admin)
                if missing:
                    for problem in missing:
                        print(f"preflight: {problem.message}", file=sys.stderr)
                    return 2
                # ensure_admin runs again inside seed and then finds the account.
                report.lines.clear()
                created_admin = report.created
                report = seed(services, config, report=report)
                if created_admin:
                    # seed() found the account just created above; say so once.
                    report.lines[0] = f"HL_Admin {ADMIN_EMAIL}: created"
                for line in report.lines:
                    print(line)
                print(
                    f"seed: done ({report.created} change(s)); sign in at "
                    f"http://localhost:5173 as {ADMIN_EMAIL}. See docs/demo/demo-script.md."
                )
            else:
                if login(services, ADMIN_EMAIL, config.password) is None:
                    print(f"purge: {ADMIN_EMAIL} cannot sign in; removing by address only.")
                for line in purge(services, config):
                    print(line)
                print("purge: done")
        except StepFailed as exc:
            print(f"failed: {exc}", file=sys.stderr)
            return 1
    finally:
        services.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
