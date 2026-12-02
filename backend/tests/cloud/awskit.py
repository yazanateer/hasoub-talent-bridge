"""The checks' own access to AWS (infra-baseline 5.2; requirement 8.2).

Most checks use only the Public_Origin. Two need the AWS API: stopping the ai-matching
Worker's task, and asking SES how much it has sent. They use the credentials of whoever runs
the checks (the usual AWS environment variables or profile), in the region given by
``CLOUD_AWS_REGION``; the Environment's name, ``CLOUD_ENV_NAME`` (default ``dev``), gives the
cluster ``hasoub-<env>`` and the Worker service ``hasoub-<env>-ai-matching-worker`` (the
names modules/service builds). They need ``ecs:ListTasks``, ``ecs:DescribeTasks``,
``ecs:StopTask`` and ``ses:GetAccount``. Without ``CLOUD_AWS_REGION`` those checks skip.
"""

import os
import time
from dataclasses import dataclass
from typing import Any

import boto3


@dataclass
class Aws:
    region: str
    env_name: str = "dev"

    @property
    def cluster(self) -> str:
        return f"hasoub-{self.env_name}"

    @property
    def worker_service(self) -> str:
        return f"hasoub-{self.env_name}-ai-matching-worker"

    def ecs(self) -> Any:
        return boto3.client("ecs", region_name=self.region)

    def sesv2(self) -> Any:
        return boto3.client("sesv2", region_name=self.region)

    def logs(self) -> Any:
        return boto3.client("logs", region_name=self.region)


def from_environment() -> Aws | None:
    region = os.getenv("CLOUD_AWS_REGION", "").strip()
    if not region:
        return None
    return Aws(region=region, env_name=os.getenv("CLOUD_ENV_NAME", "dev").strip() or "dev")


def running_tasks(ecs: Any, cluster: str, service: str) -> set[str]:
    """The ARNs of the service's tasks that are running now."""
    found: set[str] = set()
    for page in ecs.get_paginator("list_tasks").paginate(
        cluster=cluster, serviceName=service, desiredStatus="RUNNING"
    ):
        found.update(page["taskArns"])
    return found


def stop_tasks(ecs: Any, cluster: str, tasks: set[str], reason: str) -> None:
    for task in sorted(tasks):
        ecs.stop_task(cluster=cluster, task=task, reason=reason)


def wait_stopped(
    ecs: Any, cluster: str, tasks: set[str], *, timeout: float, interval: float
) -> None:
    """Return when every task is STOPPED, or fail naming the ones still up."""
    deadline = time.monotonic() + timeout
    while True:
        described = ecs.describe_tasks(cluster=cluster, tasks=sorted(tasks))["tasks"]
        up = sorted(t["taskArn"] for t in described if t.get("lastStatus") != "STOPPED")
        if not up:
            return
        if time.monotonic() >= deadline:
            raise AssertionError(
                f"ecs: the stopped Worker task(s) {up} were not STOPPED within {timeout:.0f}s"
            )
        time.sleep(interval)


def sent_last_24_hours(sesv2: Any) -> float:
    """What SES says it has sent in the last 24 hours."""
    return float(sesv2.get_account()["SendQuota"]["SentLast24Hours"])


def log_groups(logs: Any, env_name: str) -> list[str]:
    """The Environment's log groups: /hasoub/<env>/<service>, one per Service and Worker."""
    names: list[str] = []
    for page in logs.get_paginator("describe_log_groups").paginate(
        logGroupNamePrefix=f"/hasoub/{env_name}/"
    ):
        names += [group["logGroupName"] for group in page["logGroups"]]
    return sorted(names)


def _phrase(term: str) -> str:
    """A CloudWatch Logs filter pattern for exactly this text."""
    return '"' + term.replace("\\", "\\\\").replace('"', '\\"') + '"'


def has_event(logs: Any, group: str, term: str, *, since_ms: int) -> bool:
    """Whether the group holds a log event containing ``term`` since ``since_ms``."""
    for page in logs.get_paginator("filter_log_events").paginate(
        logGroupName=group, filterPattern=_phrase(term), startTime=since_ms
    ):
        if page["events"]:
            return True
    return False


def search_logs(
    logs: Any, groups: list[str], terms: list[str], *, since_ms: int
) -> dict[str, list[str]]:
    """The terms found in each log group: never the lines, which would hold the data itself."""
    found: dict[str, list[str]] = {}
    for group in groups:
        for term in terms:
            if has_event(logs, group, term, since_ms=since_ms):
                found.setdefault(group, []).append(term)
    return found
