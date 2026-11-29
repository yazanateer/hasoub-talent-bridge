"""SqsQueue and the Worker (infra-baseline 2.3; 4.4, 4.8, 8.2).

SQS is mocked by moto (no AWS account, no network), with a 1-second visibility
timeout and a dead-letter queue after 2 receives, so retries are quick.
"""

import asyncio
import json
import os
import subprocess
import sys
import uuid
from collections.abc import Callable, Iterator
from typing import Any

import boto3
import pytest
from moto import mock_aws

from app.core.config import ApplicationServiceConfigError, Settings
from app.worker.queue import WorkItem, WorkKind, build_queue
from app.worker.queue_sqs import SqsQueue, decode, encode

REGION = "eu-central-1"
MAX_ATTEMPTS = 2


class Queues:
    def __init__(self) -> None:
        self.client = boto3.client("sqs", region_name=REGION)
        self.dlq_url = self.client.create_queue(QueueName="work-dlq")["QueueUrl"]
        dlq_arn = self.client.get_queue_attributes(
            QueueUrl=self.dlq_url, AttributeNames=["QueueArn"]
        )["Attributes"]["QueueArn"]
        self.url = self.client.create_queue(
            QueueName="work",
            Attributes={
                "VisibilityTimeout": "1",
                "RedrivePolicy": json.dumps(
                    {"deadLetterTargetArn": dlq_arn, "maxReceiveCount": str(MAX_ATTEMPTS)}
                ),
            },
        )["QueueUrl"]

    def queue(self) -> SqsQueue:
        return SqsQueue(
            queue_url=self.url, region=REGION, max_attempts=MAX_ATTEMPTS, wait_seconds=0
        )

    def count(self, url: str) -> int:
        attributes = self.client.get_queue_attributes(
            QueueUrl=url,
            AttributeNames=["ApproximateNumberOfMessages", "ApproximateNumberOfMessagesNotVisible"],
        )["Attributes"]
        return int(attributes["ApproximateNumberOfMessages"]) + int(
            attributes["ApproximateNumberOfMessagesNotVisible"]
        )


@pytest.fixture
def queues() -> Iterator[Queues]:
    with mock_aws():
        yield Queues()


async def until(check: Callable[[], bool], seconds: float = 8.0) -> None:
    deadline = asyncio.get_running_loop().time() + seconds
    while not check():
        assert asyncio.get_running_loop().time() < deadline, "timed out"
        await asyncio.sleep(0.05)


def item(cycle: int = 0) -> WorkItem:
    return WorkItem(WorkKind.NUDGE_EMAIL, uuid.uuid4(), cycle)


def test_a_message_carries_only_kind_application_and_cycle() -> None:
    work = WorkItem(WorkKind.PLACEMENT, uuid.uuid4(), 0)
    assert decode(encode(work)) == work
    assert set(json.loads(encode(work))) == {"kind", "application_id", "cycle"}


async def test_every_item_is_handled_once_and_deleted(queues: Queues) -> None:
    queue = queues.queue()
    handled: list[WorkItem] = []

    async def handler(work: WorkItem) -> None:
        handled.append(work)

    items = [item(cycle) for cycle in range(5)]
    for work in items:
        await queue.enqueue(work)
    await queue.start(handler)
    await until(lambda: len(handled) == len(items))
    await queue.stop()

    assert sorted(handled, key=lambda w: w.cycle) == items
    assert queues.count(queues.url) == 0


async def test_a_failed_item_is_retried_and_others_go_on(queues: Queues) -> None:
    queue = queues.queue()
    failures: list[int] = []
    handled: list[int] = []

    async def handler(work: WorkItem) -> None:
        if work.cycle == 1 and not failures:
            failures.append(1)
            raise RuntimeError("peer down")
        handled.append(work.cycle)

    for cycle in range(3):
        await queue.enqueue(item(cycle))
    await queue.start(handler)
    await until(lambda: sorted(handled) == [0, 1, 2])
    await queue.stop()

    assert failures == [1]
    assert queues.count(queues.url) == 0


async def test_an_item_that_keeps_failing_moves_to_the_dead_letter_queue(
    queues: Queues, caplog: pytest.LogCaptureFixture
) -> None:
    queue = queues.queue()
    attempts: list[int] = []

    async def handler(work: WorkItem) -> None:
        attempts.append(work.cycle)
        raise RuntimeError("always fails")

    await queue.enqueue(item(7))
    await queue.start(handler)
    await until(lambda: queues.count(queues.dlq_url) == 1)
    await queue.stop()

    assert attempts == [7] * MAX_ATTEMPTS
    assert queues.count(queues.url) == 0
    assert "moving to the dead-letter queue" in caplog.text


async def test_a_worker_stopped_mid_item_loses_nothing(queues: Queues) -> None:
    first = queues.queue()
    started = asyncio.Event()

    async def hangs(_: WorkItem) -> None:
        started.set()
        await asyncio.sleep(3600)

    await first.enqueue(item(3))
    await first.start(hangs)
    await asyncio.wait_for(started.wait(), 5)
    await first.stop()  # the Worker is replaced while handling the item

    handled: list[int] = []

    async def finishes(work: WorkItem) -> None:
        handled.append(work.cycle)

    second = queues.queue()
    await second.start(finishes)
    await until(lambda: handled == [3])
    await second.stop()
    assert queues.count(queues.url) == 0


async def test_an_unreadable_message_is_left_for_the_dead_letter_queue(queues: Queues) -> None:
    queues.client.send_message(QueueUrl=queues.url, MessageBody="not json")
    handled: list[WorkItem] = []

    async def handler(work: WorkItem) -> None:
        handled.append(work)

    queue = queues.queue()
    await queue.start(handler)
    await until(lambda: queues.count(queues.dlq_url) == 1)
    await queue.stop()
    assert handled == []


@pytest.mark.parametrize(
    ("missing", "values"),
    [("QUEUE_URL", {"queue_url": " "}), ("CLOUD_REGION", {"region": ""})],
)
def test_a_missing_setting_fails_startup_naming_it(missing: str, values: dict[str, Any]) -> None:
    arguments: dict[str, Any] = {"queue_url": "https://q", "region": REGION, "max_attempts": 5}
    with pytest.raises(ApplicationServiceConfigError, match=missing):
        SqsQueue(**(arguments | values))


def _settings(**overrides: Any) -> Settings:
    base: dict[str, Any] = {"database_url": "postgresql+asyncpg://x:x@localhost/x"}
    return Settings(**(base | overrides), _env_file=None)


def test_the_factory_builds_sqs_from_settings(queues: Queues) -> None:
    queue = build_queue(_settings(queue_kind="sqs", queue_url=queues.url, cloud_region=REGION))
    assert isinstance(queue, SqsQueue) and queue.consumes_in_process is False
    assert build_queue(_settings()).consumes_in_process is True


def test_the_local_queue_never_loads_boto3() -> None:
    """4.10: selecting the local queue imports no AWS code."""
    script = (
        "import sys\n"
        "from app.core.config import Settings\n"
        "from app.worker.queue import build_queue\n"
        "build_queue(Settings(database_url='postgresql+asyncpg://x:x@l/x', _env_file=None))\n"
        "assert 'boto3' not in sys.modules and 'botocore' not in sys.modules, 'boto3 loaded'\n"
    )
    result = subprocess.run([sys.executable, "-c", script], capture_output=True, text=True)
    assert result.returncode == 0, result.stderr


# --- the API process and the Worker ------------------------------------------------------


async def test_with_sqs_the_api_process_only_sends(queues: Queues) -> None:
    from app.main import app

    original = app.state.queue
    app.state.queue = queues.queue()
    try:
        async with app.router.lifespan_context(app):
            assert app.state.queue._consumer is None
    finally:
        app.state.queue = original


async def test_the_worker_consumes_until_told_to_stop(queues: Queues) -> None:
    from app.main import app
    from app.worker.__main__ import run

    handled: list[int] = []

    class Recorder:
        async def handle(self, work: WorkItem) -> None:
            handled.append(work.cycle)

    originals = (app.state.queue, app.state.work_handler)
    app.state.queue, app.state.work_handler = queues.queue(), Recorder()
    stopping = asyncio.Event()
    try:
        await app.state.queue.enqueue(item(4))
        worker = asyncio.create_task(run(stopping))
        await until(lambda: handled == [4])
        stopping.set()
        assert await asyncio.wait_for(worker, 5) == 0
    finally:
        app.state.queue, app.state.work_handler = originals


def test_the_worker_refuses_a_local_queue() -> None:
    env = {k: v for k, v in os.environ.items() if not k.startswith("QUEUE_")}
    env |= {"DATABASE_URL": "postgresql+asyncpg://x:x@localhost/x", "QUEUE_KIND": "local"}
    # A timeout, so a Worker that wrongly starts consuming fails instead of hanging.
    result = subprocess.run(
        [sys.executable, "-m", "app.worker"],
        capture_output=True,
        text=True,
        env=env,
        timeout=60,
    )
    assert result.returncode == 2
    assert "QUEUE_KIND=sqs" in result.stderr
