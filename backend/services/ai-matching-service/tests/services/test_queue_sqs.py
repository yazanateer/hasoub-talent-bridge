"""SqsQueue and the Worker in ai-matching-service (infra-baseline 2.4; 4.4, 4.8, 8.2).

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

from app.core.config import Settings
from app.services.queue import build_queue
from app.services.queue_sqs import SqsQueue, decode, encode

REGION = "eu-central-1"
MAX_ATTEMPTS = 2


class Queues:
    def __init__(self) -> None:
        self.client = boto3.client("sqs", region_name=REGION)
        self.dlq_url = self.client.create_queue(QueueName="dlq")["QueueUrl"]
        dlq_arn = self.client.get_queue_attributes(
            QueueUrl=self.dlq_url, AttributeNames=["QueueArn"]
        )["Attributes"]["QueueArn"]
        attributes = {
            "VisibilityTimeout": "1",
            "RedrivePolicy": json.dumps(
                {"deadLetterTargetArn": dlq_arn, "maxReceiveCount": str(MAX_ATTEMPTS)}
            ),
        }
        self.parse_url = self.client.create_queue(QueueName="parse", Attributes=attributes)[
            "QueueUrl"
        ]
        self.match_url = self.client.create_queue(QueueName="match", Attributes=attributes)[
            "QueueUrl"
        ]

    def queue(self, url: str | None = None, name: str = "parse") -> SqsQueue:
        return SqsQueue(
            name=name,
            queue_url=url or self.parse_url,
            url_setting="QUEUE_URL",
            region=REGION,
            max_attempts=MAX_ATTEMPTS,
            wait_seconds=0,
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


def test_a_message_carries_only_the_id() -> None:
    job_id = uuid.uuid4()
    assert decode(encode(job_id)) == job_id
    assert set(json.loads(encode(job_id))) == {"id"}


async def test_every_job_is_handled_once_and_deleted(queues: Queues) -> None:
    queue = queues.queue()
    handled: list[uuid.UUID] = []

    async def handler(job_id: uuid.UUID) -> None:
        handled.append(job_id)

    jobs = [uuid.uuid4() for _ in range(5)]
    for job_id in jobs:
        await queue.enqueue(job_id)
    await queue.start(handler)
    await until(lambda: len(handled) == len(jobs))
    await queue.stop()

    assert sorted(handled) == sorted(jobs)
    assert queues.count(queues.parse_url) == 0


async def test_a_failed_parse_is_retried(queues: Queues) -> None:
    queue = queues.queue()
    failed: list[uuid.UUID] = []
    handled: list[uuid.UUID] = []
    job_id = uuid.uuid4()

    async def handler(received: uuid.UUID) -> None:
        if not failed:
            failed.append(received)
            raise RuntimeError("model timeout")
        handled.append(received)

    await queue.enqueue(job_id)
    await queue.start(handler)
    await until(lambda: handled == [job_id])
    await queue.stop()
    assert failed == [job_id] and queues.count(queues.parse_url) == 0


async def test_a_job_that_keeps_failing_moves_to_the_dead_letter_queue(
    queues: Queues, caplog: pytest.LogCaptureFixture
) -> None:
    queue = queues.queue()
    attempts: list[uuid.UUID] = []

    async def handler(job_id: uuid.UUID) -> None:
        attempts.append(job_id)
        raise RuntimeError("always fails")

    job_id = uuid.uuid4()
    await queue.enqueue(job_id)
    await queue.start(handler)
    await until(lambda: queues.count(queues.dlq_url) == 1)
    await queue.stop()

    assert attempts == [job_id] * MAX_ATTEMPTS
    assert "moving to the dead-letter queue" in caplog.text


async def test_a_worker_stopped_mid_parse_loses_nothing(queues: Queues) -> None:
    first = queues.queue()
    started = asyncio.Event()

    async def hangs(_: uuid.UUID) -> None:
        started.set()
        await asyncio.sleep(3600)

    job_id = uuid.uuid4()
    await first.enqueue(job_id)
    await first.start(hangs)
    await asyncio.wait_for(started.wait(), 5)
    await first.stop()

    handled: list[uuid.UUID] = []

    async def finishes(received: uuid.UUID) -> None:
        handled.append(received)

    second = queues.queue()
    await second.start(finishes)
    await until(lambda: handled == [job_id])
    await second.stop()
    assert queues.count(queues.parse_url) == 0


async def test_an_unreadable_message_is_left_for_the_dead_letter_queue(queues: Queues) -> None:
    queues.client.send_message(QueueUrl=queues.parse_url, MessageBody="not json")
    handled: list[uuid.UUID] = []

    async def handler(job_id: uuid.UUID) -> None:
        handled.append(job_id)

    queue = queues.queue()
    await queue.start(handler)
    await until(lambda: queues.count(queues.dlq_url) == 1)
    await queue.stop()
    assert handled == []


def _settings(**overrides: Any) -> Settings:
    base: dict[str, Any] = {"database_url": "postgresql+asyncpg://x:x@localhost/x"}
    return Settings(**(base | overrides), _env_file=None)


def test_the_factory_builds_the_parse_and_match_queues(queues: Queues) -> None:
    settings = _settings(
        queue_kind="sqs",
        queue_url=queues.parse_url,
        match_queue_url=queues.match_url,
        cloud_region=REGION,
    )
    parse, match = build_queue(settings), build_queue(settings, match=True)
    assert isinstance(parse, SqsQueue) and isinstance(match, SqsQueue)
    assert parse._url == queues.parse_url and match._url == queues.match_url
    assert parse.consumes_in_process is False
    assert build_queue(_settings()).consumes_in_process is True


@pytest.mark.parametrize(
    ("match", "missing", "overrides"),
    [
        (False, "QUEUE_URL", {"match_queue_url": "https://q"}),
        (True, "MATCH_QUEUE_URL", {"queue_url": "https://q"}),
        (False, "CLOUD_REGION", {"queue_url": "https://q", "cloud_region": ""}),
    ],
)
def test_a_missing_setting_fails_startup_naming_it(
    match: bool, missing: str, overrides: dict[str, str]
) -> None:
    settings = _settings(**({"queue_kind": "sqs", "cloud_region": REGION} | overrides))
    with pytest.raises(ValueError, match=missing):
        build_queue(settings, match=match)


def test_the_local_queue_never_loads_boto3() -> None:
    """4.10: selecting the local queue imports no AWS code."""
    script = (
        "import sys\n"
        "from app.core.config import Settings\n"
        "from app.services.queue import build_queue\n"
        "build_queue(Settings(database_url='postgresql+asyncpg://x:x@l/x', _env_file=None))\n"
        "assert 'boto3' not in sys.modules and 'botocore' not in sys.modules, 'boto3 loaded'\n"
    )
    result = subprocess.run([sys.executable, "-c", script], capture_output=True, text=True)
    assert result.returncode == 0, result.stderr


# --- the API process and the Worker ------------------------------------------------------


async def test_with_sqs_the_api_process_only_sends(queues: Queues) -> None:
    from types import SimpleNamespace

    from app.main import start_in_process_consumers

    async def never(_: uuid.UUID) -> None:
        raise AssertionError("the API process consumed")

    worker = SimpleNamespace(handle=never)
    sqs = SimpleNamespace(
        queue=queues.queue(),
        match_queue=queues.queue(queues.match_url, "match"),
        parse_worker=worker,
        match_worker=worker,
    )
    assert await start_in_process_consumers(sqs) is False
    assert sqs.queue._consumer is None and sqs.match_queue._consumer is None

    from app.services.queue import LocalQueue

    local = SimpleNamespace(
        queue=LocalQueue(), match_queue=LocalQueue(), parse_worker=worker, match_worker=worker
    )
    assert await start_in_process_consumers(local) is True
    await local.queue.stop()
    await local.match_queue.stop()


async def test_the_worker_consumes_a_parse_job_and_a_match_task(queues: Queues) -> None:
    from app.main import app
    from app.worker.__main__ import run

    parsed: list[uuid.UUID] = []
    matched: list[uuid.UUID] = []

    class Recorder:
        def __init__(self, into: list[uuid.UUID]) -> None:
            self.into = into

        async def handle(self, job_id: uuid.UUID) -> None:
            self.into.append(job_id)

        async def stop(self) -> None:
            return None

    state = app.state
    originals = (state.queue, state.match_queue, state.parse_worker, state.match_worker)
    closed: list[bool] = []

    async def close_clients() -> None:
        closed.append(True)

    original_close = state.close_clients
    state.queue, state.match_queue = queues.queue(), queues.queue(queues.match_url, "match")
    state.parse_worker, state.match_worker = Recorder(parsed), Recorder(matched)
    state.close_clients = close_clients
    stopping = asyncio.Event()
    parse_id, task_id = uuid.uuid4(), uuid.uuid4()
    try:
        await state.queue.enqueue(parse_id)
        await state.match_queue.enqueue(task_id)
        worker = asyncio.create_task(run(stopping))
        await until(lambda: parsed == [parse_id] and matched == [task_id])
        stopping.set()
        assert await asyncio.wait_for(worker, 5) == 0
        assert closed == [True]
    finally:
        state.queue, state.match_queue, state.parse_worker, state.match_worker = originals
        state.close_clients = original_close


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
